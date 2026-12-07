"""节点侧结构化用量采集运行器。不安装定时任务，不猜测 Muse API，不唤醒模型。"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from urllib.request import Request, build_opener, ProxyHandler
from urllib.parse import urlsplit
from urllib.error import HTTPError


def private_json(path):
    path = Path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('配置与状态文件必须由当前用户持有，且仅当前用户可读写')
    return json.loads(path.read_text())


def save(path, data):
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run(config_path, state_dir, event='interval', now=None):
    now = time.time() if now is None else now
    config = private_json(config_path)
    origin = config['platform_url'].rstrip('/')
    url = urlsplit(origin)
    if url.scheme != 'https' and not (url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1')):
        raise ValueError('平台必须为 HTTPS，开发环境仅允许回环 HTTP')
    if url.path or url.query or url.fragment or url.username or url.password:
        raise ValueError('平台地址须为不含路径或凭据的 origin')
    folder = Path(state_dir)
    if folder.is_symlink():
        raise ValueError('状态目录不能是符号链接')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise ValueError('状态目录必须仅当前用户可访问')
    opener = build_opener(ProxyHandler({}))
    def request(path, data=None):
        req = Request(origin + path, data=None if data is None else json.dumps(data).encode(),
                      headers={'Authorization': 'Bearer ' + config['exec_token'], 'Content-Type': 'application/json'})
        with opener.open(req, timeout=15) as response:
            return json.load(response)
    lock_fd = os.open(folder / 'lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'state': 'already_running'}
        path = folder / 'state.json'
        state = private_json(path) if path.exists() else {}
        if state.get('platform') not in (None, origin) or state.get('account') not in (None, config['account']):
            raise ValueError('状态目录已属于其他账号或平台，请使用独立目录')
        if state.get('halted'):
            return {'state': 'halted', 'reason': '凭据或协议需核对；更新配置并使用新的状态目录后恢复'}
        # 先重传待确认采样；网络不确定不会重复调用采集器。
        if not state.get('pending') and now - state.get('last_attempt', 0) < (60 if event == 'task_completed' else 900):
            return {'state': 'coalesced'}
        try:
            info = request('/api/nodes/self')
            if info['account'] != config['account']:
                raise ValueError('令牌解析账号与配置不同')
            if not state.get('pending'):
                provider = config.get('usage_source')
                sample = {'sample_id': uuid.uuid4().hex, 'sampled_at': now,
                          'credential_version': info['credential_version'], 'source': 'not_configured',
                          'adapter_version': 'collector-v1', 'state': 'unsupported',
                          'reason': '尚未配置已验证的结构化来源；没有读取窗口或调用模型'}
                if provider:
                    command = provider.get('command')
                    if (provider.get('no_model_call') is not True or provider.get('type') not in ('structured_tool', 'official_api')
                            or not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command)
                            or not Path(command[0]).is_absolute()):
                        raise ValueError('采集器须显式确认无模型调用，并使用已审核的结构化命令绝对路径和参数数组')
                    sample.update(source=provider['name'], adapter_version=provider['version'])
                    try:
                        # 不把平台执行凭据或进程环境传给数据来源命令；仅保留基础运行环境。
                        env = {k: os.environ[k] for k in ('PATH', 'HOME', 'LANG', 'TMPDIR') if k in os.environ}
                        with tempfile.TemporaryFile() as output:
                            result = subprocess.run(command, stdout=output, stderr=subprocess.DEVNULL, timeout=20, env=env, check=False)
                            output.seek(0)
                            raw = output.read(65537)
                        if result.returncode or len(raw) > 65536:
                            raise ValueError('采集命令失败或输出过大')
                        value = json.loads(raw)
                        if not isinstance(value, dict):
                            raise ValueError('结构化结果须为对象')
                        if value.get('account') != config['account']:
                            raise ValueError('结构化数据账号不匹配')
                        sample.update({k: value[k] for k in ('period','metering','used_pct','reset_at','additional') if k in value})
                        sample.update(state='ok', source_type=provider['type'], reason='')
                    except (OSError, ValueError, subprocess.TimeoutExpired):
                        sample.update(state='unavailable', reason='结构化来源不可用或账号无法核对；未估算用量')
                state.update(platform=origin, account=config['account'], pending=sample, last_attempt=now)
                save(path, state)
            if state['pending']['credential_version'] != info['credential_version']:
                state['halted'] = True
                save(path, state)
                return {'state': 'halted', 'reason': '待回传采样属于旧凭据版本，需核对后使用新的状态目录'}
            result = request('/api/usage/report', state['pending'])
            state['pending'] = None
            state['last_successful_report'] = now
            save(path, state)
            return {'state': 'reported', 'duplicate': result['duplicate']}
        except HTTPError as error:
            if error.code in (400, 401, 403, 409):
                state['halted'] = True
                save(path, state)
            return {'state': 'halted' if state.get('halted') else 'retry_pending', 'http_status': error.code}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--state-dir', required=True, type=Path)
    parser.add_argument('--event', choices=('interval','task_completed'), default='interval')
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.config, args.state_dir, args.event), ensure_ascii=False))
    except (OSError, ValueError, KeyError):
        print(json.dumps({'state':'unavailable','reason':'采集配置或网络不可用，请核对本机配置；未输出凭据'}, ensure_ascii=False))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
