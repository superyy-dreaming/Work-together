"""显式身份关联及渐进迁移。关联历史证据，不重写旧执行记录。"""
import hashlib
import time
from app.domain import ApiError, account_name, text

LEGACY = '__legacy_global__'


def canonical(c, account):
    row = c.execute('SELECT account FROM identity_aliases WHERE alias=?', (account,)).fetchone()
    return row[0] if row else account


def members(c, account):
    account = canonical(c, account)
    return [account, *[r[0] for r in c.execute('SELECT alias FROM identity_aliases WHERE account=?', (account,))]]


def same(c, left, right):
    return canonical(c, left).casefold() == canonical(c, right).casefold()


def occupancy(c, account):
    names = members(c, account)
    placeholders = ','.join('?' for _ in names)
    active = [dict(r) for r in c.execute(f'''SELECT t.id,t.title,e.attempt_id,e.executor,e.claimed
        FROM executions e JOIN tasks t ON t.id=e.task_id WHERE e.executor IN ({placeholders})
        AND e.state='running' ORDER BY e.claimed''', names)]
    unknown = c.execute(f'''SELECT COUNT(*) FROM tasks t WHERE t.assignee IN ({placeholders})
        AND t.status='running' AND NOT EXISTS(SELECT 1 FROM executions e WHERE e.dispatch_id=t.dispatch_id)''', names).fetchone()[0]
    return {'running': len(active), 'untracked': unknown, 'capacity': 1, 'tasks': active,
            'state': 'needs_review' if unknown or len(active) > 1 else 'running' if active else 'idle'}


class Migration:
    def __init__(self, service):
        self.s = service

    @staticmethod
    def row(c):
        return c.execute('SELECT * FROM legacy_migration WHERE id=1').fetchone()

    @staticmethod
    def control(c):
        row = c.execute('SELECT * FROM dispatch_control WHERE id=1').fetchone()
        return dict(row) if row else {'frozen': 0, 'allowed_dispatch': None, 'version': 0, 'reason': ''}

    def view(self, c):
        row = self.row(c)
        if not row:
            return None
        return {**{k: row[k] for k in ('account', 'state', 'started', 'verified_task', 'verified_at', 'retired_at', 'canary_dispatch')}, 'link_ready': self.link_ready(c, row)}

    @staticmethod
    def link_ready(c, row):
        if not row or not row['canary_dispatch']:
            return False
        task = c.execute("""SELECT 1 FROM tasks t JOIN executions e ON e.dispatch_id=t.dispatch_id
            JOIN node_settings n ON n.account=e.executor
            WHERE t.dispatch_id=? AND t.assignee=? AND e.executor=? AND e.claimed>=?
            AND t.status='accepted' AND n.credential_version=?""",
            (row['canary_dispatch'], row['account'], row['account'], row['started'], row['credential_version'])).fetchone()
        return bool(task)

    def guard(self, c, identity, dispatch=None):
        row = self.row(c)
        if row and identity.legacy:
            raise ApiError(409, 'legacy_retiring', '旧入口已停止新领取，请使用本账号独立配置；原执行仍可回传')
        if row and row['state'] == 'migrating' and not self.link_ready(c, row) and identity.account == row['account'] and (not dispatch or dispatch != row['canary_dispatch']):
            raise ApiError(409, 'migration_verification_pending', '先完成当前账号的定向接入验证，原排队任务保持不变')
        control = self.control(c)
        if control['frozen'] and (not dispatch or dispatch != control['allowed_dispatch']):
            raise ApiError(409, 'dispatch_frozen', '迁移维护中，暂不派发新任务；已领取任务可继续回传')

    def candidate(self, c, identity):
        row = self.row(c)
        if row and row['state'] == 'migrating' and not self.link_ready(c, row) and identity.account == row['account']:
            return row['canary_dispatch']
        return self.control(c)['allowed_dispatch']

    def canary(self, token, data):
        self.s.require_admin(token)
        dispatch = text(data, 'dispatch_id', 128)
        with self.s.session(write=True) as c:
            row = self.row(c)
            task = c.execute('SELECT * FROM tasks WHERE dispatch_id=?', (dispatch,)).fetchone()
            if not row or row['state'] != 'migrating' or not task or task['status'] != 'queued' or task['assignee'] != row['account'] or task['created'] < row['started']:
                raise ApiError(409, 'invalid_canary', '请选择迁移后新建、指定给当前账号的待领取验证任务')
            if row['canary_dispatch'] and row['canary_dispatch'] != dispatch:
                raise ApiError(409, 'canary_exists', '已有验证任务，不能重复派发')
            c.execute('UPDATE legacy_migration SET canary_dispatch=? WHERE id=1', (dispatch,))
            self.s.event(c, 'migration_canary_selected', 'admin', task_id=task['id'], account=row['account'])
            return self.view(c)

    def configure(self, token, data):
        self.s.require_admin(token)
        frozen = data.get('frozen')
        if type(frozen) is not bool:
            raise ApiError(400, 'invalid_control', 'frozen 须为布尔值')
        allowed = data.get('allowed_dispatch') or None
        reason = text(data, 'reason', 500)
        with self.s.session(write=True) as c:
            old = self.control(c)
            if data.get('version') != old['version']:
                raise ApiError(409, 'control_changed', '维护控制已变化，请重新读取版本')
            if allowed:
                row = self.row(c)
                task = c.execute('SELECT * FROM tasks WHERE dispatch_id=?', (allowed,)).fetchone()
                if not frozen or not row or not task or task['assignee'] != row['account'] or task['status'] != 'queued':
                    raise ApiError(400, 'invalid_canary', '仅能放行定向迁移账号的一项待领取任务')
            c.execute('INSERT OR REPLACE INTO dispatch_control VALUES(1,?,?,?,?,?)',
                      (int(frozen), allowed, old['version'] + 1, reason, time.time()))
            self.s.event(c, 'dispatch_frozen' if frozen else 'dispatch_resumed', 'admin')
            return self.control(c)

    def begin(self, token, data):
        self.s.require_admin(token)
        account = account_name(data)
        if account == LEGACY:
            raise ApiError(400, 'reserved_identity', '目标必须为普通账号')
        if data.get('confirm_same_identity') is not True:
            raise ApiError(400, 'identity_confirmation', '需确认旧入口和目标账号属于同一执行身份')
        with self.s.session(write=True) as c:
            previous = self.row(c)
            if previous:
                if previous['account'] != account:
                    raise ApiError(409, 'migration_exists', '已关联其他账号，不能覆盖')
                return self.view(c)
            if not self.control(c)['frozen']:
                raise ApiError(409, 'freeze_required', '关联前先冻结新派发，保留队列和已有执行')
            if not self.s.poll_handle or self.s.legacy_account not in ('', account):
                raise ApiError(409, 'legacy_configuration', '旧入口未配置或已映射到其他身份')
            node = self.s.credential_row(c, account)
            if any(occupancy(c, a)['running'] or occupancy(c, a)['untracked'] for a in (LEGACY, account)):
                raise ApiError(409, 'identity_busy', '旧入口或目标账号仍有执行，需先完成并核对')
            now = time.time()
            c.execute('INSERT INTO identity_aliases VALUES(?,?,?,?)', (LEGACY, account, now, 'admin'))
            c.execute('INSERT INTO legacy_migration VALUES(1,?,?,?,?,?,?,NULL,NULL,NULL,NULL,NULL)',
                      (account, 'migrating', now, node['credential_version'],
                       hashlib.sha256(token.encode()).hexdigest(), hashlib.sha256(self.s.poll_handle.encode()).hexdigest()))
            self.s.event(c, 'legacy_identity_linked', 'admin', account=account)
            return self.view(c)

    def verify(self, token, data):
        self.s.require_admin(token)
        task_id = text(data, 'task_id', 128)
        evidence = text(data, 'natural_poll_evidence', 2000)
        if data.get('natural_poll_confirmed') is not True:
            raise ApiError(400, 'natural_evidence_required', '需人工核对真实节点的自然轮询证据，模拟请求不能替代')
        with self.s.session(write=True) as c:
            row = self.row(c)
            if not row or row['state'] == 'retired':
                raise ApiError(409, 'migration_state', '当前不处于验证阶段')
            node = self.s.credential_row(c, row['account'])
            task = c.execute('''SELECT t.status,t.assignee,t.dispatch_id,e.executor,e.claimed FROM tasks t
                JOIN executions e ON e.dispatch_id=t.dispatch_id WHERE t.id=?''', (task_id,)).fetchone()
            poll = c.execute('''SELECT last_seen,poll_count FROM poll_observations WHERE source='node'
                AND account=? AND credential_key=?''', (row['account'], hashlib.sha256(node['handle'].encode()).hexdigest())).fetchone()
            if (node['credential_version'] != row['credential_version'] or not task
                    or task['assignee'] != row['account'] or task['executor'] != row['account']
                    or task['dispatch_id'] != row['canary_dispatch'] or task['status'] != 'accepted' or task['claimed'] < row['started']
                    or not poll or poll['last_seen'] < row['started'] or poll['poll_count'] < 2):
                raise ApiError(409, 'migration_unverified', '独立入口的当前凭据轮询、定向执行及验收证据尚不完整')
            c.execute("UPDATE legacy_migration SET state='verified',verified_task=?,verified_at=?,evidence=? WHERE id=1",
                      (task_id, time.time(), evidence))
            self.s.event(c, 'legacy_migration_verified', 'admin', account=row['account'])
            return self.view(c)

    def retire(self, token, data):
        self.s.require_admin(token)
        with self.s.session(write=True) as c:
            row = self.row(c)
            if not row or row['state'] not in ('verified', 'retired'):
                raise ApiError(409, 'migration_unverified', '独立接入验证通过后才可退役')
            if row['state'] == 'retired':
                return self.view(c)
            slot = occupancy(c, row['account'])
            if not self.control(c)['frozen'] or slot['running'] or slot['untracked']:
                raise ApiError(409, 'retirement_busy', '退役前须冻结新派发并确认本账号执行已结束')
            if (data.get('old_hook_stopped') is not True or self.s.poll_handle
                    or hashlib.sha256(token.encode()).hexdigest() == row['admin_fingerprint']):
                raise ApiError(409, 'credentials_not_retired', '需停止旧 hook、移除旧句柄并更换管理员令牌')
            node = self.s.credential_row(c, row['account'])
            if node['credential_version'] != row['credential_version']:
                raise ApiError(409, 'migration_unverified', '目标凭据已改变，必须重新验证')
            c.execute("UPDATE legacy_migration SET state='retired',retired_at=? WHERE id=1", (time.time(),))
            self.s.event(c, 'legacy_retired', 'admin', account=row['account'])
            return self.view(c)
