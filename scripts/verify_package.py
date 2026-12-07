"""在临时目录核对发布包及哈希，再以随机测试凭据启动并完成真实 HTTP 流程。"""
import argparse
import base64
import struct
import zlib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.package import STATIC_SUFFIXES, DOCUMENT_FILES, PUBLIC_MARKDOWN

OPENER = build_opener(ProxyHandler({}))


def unpack_verified(archive: Path, destination: Path) -> dict:
    """不使用 extractall，不接受链接、未知文件、重复条目或不匹配清单。"""
    with tarfile.open(archive) as bundle:
        members = bundle.getmembers()
        names = [member.name for member in members]
        if len(names) != len(set(names)) or "release-manifest.json" not in names:
            raise ValueError("清单缺失或条目重复")
        payload = {}
        for member in members:
            name = PurePosixPath(member.name)
            if (not member.isfile() or name.is_absolute() or ".." in name.parts
                    or any(part.startswith(".") for part in name.parts) or member.size > 4 * 1024 * 1024):
                raise ValueError("包内路径、类型或大小无效")
            permitted = (member.name == "release-manifest.json"
                         or member.name in DOCUMENT_FILES
                         or member.name == PUBLIC_MARKDOWN
                         or len(name.parts) == 2 and name.parts[0] == "app" and name.suffix == ".py"
                         or name.parts[:2] == ("app", "static")
                         and (name.suffix in STATIC_SUFFIXES or name.name == "LICENSE.txt"))
            if not permitted:
                raise ValueError(f"非发布文件：{name}")
            payload[member.name] = bundle.extractfile(member).read()
        manifest = json.loads(payload.pop("release-manifest.json"))
        actual = {name: hashlib.sha256(data).hexdigest() for name, data in payload.items()}
        if actual != manifest.get("files"):
            raise ValueError("文件清单或 SHA-256 不匹配")
        required = {"app/__init__.py", "app/server.py", "app/storage.py", "app/service.py",
                    "app/static/index.html", "app/static/app.js", "app/static/styles.css"}
        if not required <= payload.keys():
            raise ValueError("发布包缺少运行模块")
        if PUBLIC_MARKDOWN in payload:
            needed = {"README.md", "docs/muse-onboarding.md", "app/static/muse-onboarding.html"}
            if not needed <= payload.keys():
                raise ValueError("发布包缺少指南源文档或README")
            source = payload["docs/muse-onboarding.md"]
            if source != payload[PUBLIC_MARKDOWN] or hashlib.sha256(source).hexdigest().encode() not in payload["app/static/muse-onboarding.html"]:
                raise ValueError("发布包的指南源码、下载和网页不同步")
        for name, data in payload.items():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(data)
    return manifest


def smoke(directory: Path) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)
    env = dict(os.environ, MVP_DB=str(directory / "test.db"), EXEC_TOKEN=token,
               POLL_HANDLE=secrets.token_urlsafe(32), LEGACY_ACCOUNT="", PORT=str(port),
               PYTHONDONTWRITEBYTECODE="1", PYTHONPATH="")
    base = f"http://127.0.0.1:{port}"

    def request(path, body=None, auth=token):
        req = Request(base + path, data=None if body is None else json.dumps(body).encode(),
                      headers={"Authorization": "Bearer " + auth, "Content-Type": "application/json"})
        with OPENER.open(req, timeout=2) as response:
            raw = response.read()
            return json.loads(raw) if response.headers.get_content_type() == "application/json" else raw

    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen([sys.executable, str(directory / "app/server.py")],
                                   cwd=directory, env=env, stdout=log, stderr=log)
        try:
            for _ in range(50):
                if process.poll() is not None:
                    raise RuntimeError("候选包服务提前退出")
                try:
                    request("/api/status")
                    break
                except URLError:
                    time.sleep(.1)
            else:
                raise RuntimeError("候选包服务未启动")
            for asset in sorted((directory / "app/static").rglob("*")):
                if asset.is_file():
                    request("/static/" + asset.relative_to(directory / "app/static").as_posix(), auth="")
            if b"<html" not in request("/", auth=""):
                raise RuntimeError("首页内容异常")
            if (directory / "docs/muse-onboarding.md").exists():
                if request("/static/muse-onboarding.md", auth="") != (directory / "docs/muse-onboarding.md").read_bytes():
                    raise RuntimeError("发布包的指南下载与正文不一致")
                from urllib.error import HTTPError
                for private in ("/README.md", "/docs/runbook.md", "/static/../README.md", "/static/docs/runbook.md"):
                    try:
                        request(private, auth="")
                    except HTTPError as error:
                        if error.code != 404:
                            raise
                    else:
                        raise RuntimeError("内部文档不应公开：" + private)
            worker = request("/api/nodes", {"account": "package-smoke@example.invalid"})
            task = request("/api/tasks", {"title": "发布包测试", "details": "只整理合成文本"})
            if request("/api/status")["nodes"][0]["contact"]["state"] != "never":
                raise RuntimeError("配置创建被误记为节点联系")
            polled = request(worker["poll_url"], auth="")
            if not polled["has_task"] or polled["dispatch_id"] != task["dispatch_id"]:
                raise RuntimeError("轮询协议异常")
            if request("/api/status")["nodes"][0]["contact"]["state"] != "recent":
                raise RuntimeError("轮询联系证据未保存")
            claim = request("/api/tasks/claim", {"dispatch_id": task["dispatch_id"]}, worker["exec_token"])
            if claim["already_claimed"]:
                raise RuntimeError("首次领取异常")
            result = {"dispatch_id": task["dispatch_id"], "result": "合成测试产物",
                      "attempt_id": claim["attempt_id"], "epoch": claim["epoch"]}
            for _ in range(2):
                if request("/api/tasks/finish", result, worker["exec_token"]) != {"ok": True}:
                    raise RuntimeError("回传或重试异常")
            request("/api/tasks/accept", {"id": task["id"]})
            if request("/api/tasks/" + task["id"])["task"]["status"] != "accepted":
                raise RuntimeError("验收状态异常")
            evidence = request("/api/status")["nodes"][0]["execution_evidence"]["last_completed"]
            if evidence["task_id"] != task["id"] or not evidence["accepted_at"]:
                raise RuntimeError("领取回传与验收证据异常")
            publisher = request("/api/publishers", {"account": "publisher@example.invalid", "reviewer": "review@example.invalid"})
            rule_task = request("/api/tasks", {
                "title": "独立后台规则审核", "review_policy": "rules", "rules_authorized": True,
                "rules": {"kind": "json_sort", "records": [{"id": 2}, {"id": 1}],
                          "sort_key": "id", "direction": "asc"}}, publisher["publisher_token"])
            request("/api/tasks/claim", {"dispatch_id": rule_task["dispatch_id"]}, worker["exec_token"])
            request("/api/tasks/finish", {"dispatch_id": rule_task["dispatch_id"],
                                          "result": '[{"id":1},{"id":2}]'}, worker["exec_token"])
            # 独立进程读取持久作业；不调用浏览器，不依赖 Web 进程线程。
            subprocess.run([sys.executable, str(directory / "app/worker.py"), "--once"],
                           cwd=directory, env=dict(env, EXEC_TOKEN="", POLL_HANDLE=""),
                           stdout=log, stderr=log, timeout=15, check=True)
            reviewed = request("/api/tasks/" + rule_task["id"], auth=publisher["publisher_token"])
            if reviewed["task"]["status"] != "accepted" or reviewed["review"]["job"]["decision"] != "rules":
                raise RuntimeError("独立规则审核进程未完成验收")
            event = request(publisher["inbox_poll_url"], auth="")
            item = request("/api/reviews/claim", {"event_id": event["event_id"]}, publisher["review_token"])
            request("/api/reviews/ack", {"event_id": event["event_id"], "receipt": item["receipt"]},
                    publisher["review_token"])
            # 生图路径使用合成 PNG，不调用生成模型、不冒充 Muse 能力验证。
            image_task = request("/api/tasks", {
                "title": "发布包生图协议测试", "task_type": "image", "assignee": worker["account"],
                "generation_authorized": True, "criteria": "合成纯色方形协议样本",
                "image": {"prompt": "蓝色方形", "count": 1, "aspect_ratio": "1:1"}})
            if request(worker["poll_url"], auth="")["has_task"]:
                raise RuntimeError("旧轮询误派生图任务")
            if not request(worker["poll_url"] + "?image_protocol=1", auth="")["has_task"]:
                raise RuntimeError("生图轮询不可用")
            image_execution = request("/api/tasks/claim", {
                "dispatch_id": image_task["dispatch_id"], "image_protocol": 1}, worker["exec_token"])
            def chunk(kind, value):
                return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value) & 0xffffffff)
            png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0))
                   + chunk(b"IDAT", zlib.compress((b"\0" + b"\x22\x66\xaa" * 64) * 64)) + chunk(b"IEND", b""))
            binding = {"dispatch_id": image_task["dispatch_id"], "attempt_id": image_execution["attempt_id"], "epoch": 1}
            artifact = request("/api/tasks/images", {**binding, "slot": 1, "alt": "合成蓝色方形",
                "png_base64": base64.b64encode(png).decode()}, worker["exec_token"])
            request("/api/tasks/finish", {**binding, "result": "合成协议样本"}, worker["exec_token"])
            if request("/api/images/" + artifact["id"]) != png:
                raise RuntimeError("图片产物读取不一致")
            request("/api/tasks/accept", {"id": image_task["id"], "reviewed_images": [artifact["id"]]})
            own = request('/api/nodes/self', auth=worker['exec_token'])
            if own['account'] != worker['account'] or 'exec_token' in own:
                raise RuntimeError('独立身份核对异常')
            request('/api/usage/report', {'sample_id':'package-test', 'credential_version':own['credential_version'],
                'sampled_at':time.time(), 'state':'ok', 'source':'package-synthetic', 'source_type':'structured_tool',
                'adapter_version':'v1','period':'weekly','metering':'metered','used_pct':23}, worker['exec_token'])
            model = request('/api/status')
            if model['nodes'][0]['usage_status']['remaining_pct'] != 77:
                raise RuntimeError('剩余用量计算异常')
            session = request("/api/verification/start", {
                "account": worker["account"], "adapter": "package-smoke-v1",
                "budget": "3 synthetic tasks", "scope_confirmed": True})
            polled = request("/api/verification/poll", auth=worker["exec_token"])
            challenge = request("/api/verification/challenge/" + polled["trial_id"], auth=worker["exec_token"])
            request("/api/verification/claim", challenge, worker["exec_token"])
            if session["state"] == "verified":
                raise RuntimeError("未采集证据却误判验证通过")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="muse-package-") as path:
            directory = Path(path)
            manifest = unpack_verified(args.archive, directory)
            smoke(directory)
        print(json.dumps({"verified": True, "commit": manifest["commit"],
                          "files": len(manifest["files"]), "python": sys.version.split()[0],
                          "baseline_snapshot": manifest["baseline_snapshot"],
                          "production_approved": False}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, tarfile.TarError) as error:
        print(f"发布包校验失败：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
