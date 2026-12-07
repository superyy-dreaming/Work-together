"""用量采集与任务执行分离；没有证据时不估算，不用采集失败清空最近成功值。"""
from datetime import datetime
import hashlib
import json
import math
import time
from app.domain import ApiError, text

INTERVAL = 900
STALE_AFTER = 1800


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def number(value, name, maximum=None):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or maximum is not None and value > maximum:
        raise ApiError(400, 'invalid_usage', f'{name} 数值无效')
    return value


def reset_time(value):
    if not isinstance(value, str) or not value:
        raise ApiError(400, 'invalid_reset', '重置时间须为带时区的 ISO 8601 时间')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.timestamp()
    except (ValueError, OverflowError) as error:
        raise ApiError(400, 'invalid_reset', '重置时间须为带时区的 ISO 8601 时间') from error


class Telemetry:
    def __init__(self, service):
        self.s = service

    def report(self, token, data):
        sample_id = text(data, 'sample_id', 128)
        source = text(data, 'source', 256)
        adapter = text(data, 'adapter_version', 128)
        state = data.get('state')
        if state not in ('ok', 'unavailable', 'unsupported', 'auth_required'):
            raise ApiError(400, 'invalid_usage_state', '采集状态无效')
        sampled = number(data.get('sampled_at'), '采集时间')
        if sampled > time.time() + 300:
            raise ApiError(400, 'future_sample', '采集时间超前，请核对节点时钟')
        payload = {'state': state, 'source': source, 'adapter_version': adapter,
                   'sampled_at': sampled, 'reason': text(data, 'reason', 500, optional=True)}
        if state == 'ok':
            if data.get('source_type') not in ('official_api', 'structured_tool'):
                raise ApiError(400, 'structured_source_required', '仅支持官方接口或结构化工具，不接收截图或估算')
            period = data.get('period')
            if period not in ('weekly', 'monthly', 'daily', 'custom', 'unknown'):
                raise ApiError(400, 'invalid_period', '请明确额度周期，无法判断时填 unknown')
            metering = data.get('metering')
            if metering not in ('metered', 'unmetered', 'unknown'):
                raise ApiError(400, 'invalid_metering', '计量状态无效')
            used = number(data.get('used_pct'), '已用百分比', 100) if metering == 'metered' else None
            if metering != 'metered' and data.get('used_pct') is not None:
                raise ApiError(400, 'invalid_usage', '未知或非计量额度不能填写百分比')
            reset = data.get('reset_at')
            if reset is not None:
                if reset_time(reset) <= sampled:
                    raise ApiError(400, 'expired_sample', '重置时间已过，请重新采集当前周期')
            extra = data.get('additional')
            if extra is not None:
                if not isinstance(extra, dict):
                    raise ApiError(400, 'invalid_additional', '附加额度格式无效')
                extra = {'remaining': number(extra.get('remaining'), '附加剩余额度'),
                         'unit': text(extra, 'unit', 40)}
            payload.update(source_type=data['source_type'], period=period, metering=metering,
                           used_pct=used, reset_at=reset, additional=extra)
        elif any(k in data for k in ('used_pct', 'additional', 'reset_at', 'metering', 'period')):
            raise ApiError(400, 'invalid_usage', '失败记录不应携带估算或旧用量值')
        raw = encode(payload)
        digest = hashlib.sha256(raw.encode()).hexdigest()
        with self.s.session(write=True) as c:
            identity = self.s.identity(c, token)
            if identity.legacy:
                raise ApiError(403, 'node_required', '采集上报必须使用账号独立执行凭据')
            if data.get('account', identity.account) != identity.account:
                raise ApiError(403, 'wrong_account', '只能上报本账号用量')
            version = self.s.credential_row(c, identity.account)['credential_version']
            if data.get('credential_version') != version:
                raise ApiError(409, 'credentials_changed', '采集凭据版本不匹配，请重新核对 /api/nodes/self')
            existing = c.execute('SELECT digest,credential_version FROM usage_samples WHERE account=? AND sample_id=?',
                                 (identity.account, sample_id)).fetchone()
            if existing:
                if existing['digest'] != digest or existing['credential_version'] != version:
                    raise ApiError(409, 'sample_conflict', '相同采集编号不能覆盖不同结果')
                return {'ok': True, 'duplicate': True}
            c.execute('INSERT INTO usage_samples VALUES(?,?,?,?,?,?,?,?,?,?)',
                      (identity.account, sample_id, version, sampled, time.time(), state, source, adapter, raw, digest))
        return {'ok': True, 'duplicate': False}

    @staticmethod
    def snapshot(c, account, version, now):
        params = (account, version)
        latest = c.execute('''SELECT * FROM usage_samples WHERE account=? AND credential_version=?
            ORDER BY sampled_at DESC,received_at DESC LIMIT 1''', params).fetchone()
        good = c.execute('''SELECT * FROM usage_samples WHERE account=? AND credential_version=? AND state='ok'
            ORDER BY sampled_at DESC,received_at DESC LIMIT 1''', params).fetchone()
        result = {'state': 'not_connected', 'used_pct': None, 'remaining_pct': None,
                  'last_remaining_pct': None, 'period': 'unknown', 'reset_at': None, 'sampled_at': None,
                  'last_attempt_at': latest['sampled_at'] if latest else None,
                  'source': None, 'source_type': None, 'additional': None, 'collection_interval': INTERVAL,
                  'provenance': 'unverified', 'reason': ''}
        if good:
            value = json.loads(good['payload'])
            result.update({k: value.get(k) for k in ('used_pct', 'period', 'reset_at', 'metering', 'additional', 'source', 'source_type')})
            result.update(sampled_at=good['sampled_at'], state='recent', provenance='node_structured', adapter_version=good['adapter'])
        else:
            old = c.execute('''SELECT u.*,m.source FROM usage u LEFT JOIN usage_meta m ON m.account=u.account
                WHERE u.account=?''', (account,)).fetchone()
            if old:
                result.update(used_pct=old['pct'], reset_at=old['reset_at'], sampled_at=old['reported'],
                              source=old['source'] or 'unknown', provenance='legacy_report', state='reported')
        if result['used_pct'] is not None:
            result['last_remaining_pct'] = round(100 - result['used_pct'], 4)
            result['remaining_pct'] = result['last_remaining_pct']
        if result['sampled_at'] is not None and now - result['sampled_at'] > STALE_AFTER:
            result['state'] = 'stale'
        if result['reset_at']:
            try:
                if reset_time(result['reset_at']) <= now:
                    result.update(state='reset_due', remaining_pct=None)
            except ApiError:
                result['reset_at'] = None
        if latest and latest['state'] != 'ok':
            result.update(state=latest['state'], reason=json.loads(latest['payload'])['reason'])
        return result
