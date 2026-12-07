"""业务事务与身份边界；HTTP 和页面不直接拼装业务写入。"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import math
import re
import secrets
import sqlite3
import time
import threading
from typing import Callable, Iterator
from app.presence import Presence, credential_key, execution_evidence


from app.domain import ApiError, text, account_name
from app.review import Review, contract, rule_instructions, encode
from app.autonomy import Autonomy
from app.identity import Migration, canonical, members, same, occupancy
from app.telemetry import Telemetry
from app.images import Images, spec as image_spec, instructions as image_instructions


@dataclass(frozen=True)
class Identity:
    account: str
    legacy: bool = False


TASK_SELECT = """SELECT t.*, e.attempt_id, e.executor, e.claimed AS claimed_at,
    e.finished AS finished_at, e.epoch, e.state AS execution_state,
    CASE WHEN EXISTS(SELECT 1 FROM image_tasks i WHERE i.task_id=t.id) THEN 'image' ELSE 'text' END AS task_type
    FROM tasks t LEFT JOIN executions e ON e.dispatch_id=t.dispatch_id"""


class Service:
    def __init__(self, connection: Callable[[], sqlite3.Connection], admin_token: str,
                 poll_handle: str, legacy_account: str = ""):
        self.connection = connection
        self.admin_token = admin_token
        self.poll_handle = poll_handle
        self.legacy_account = legacy_account
        self.presence = Presence(connection)
        self._poll_lock = threading.Lock()
        self.review = Review(self)
        self.autonomy = Autonomy(self)
        self.images = Images(self)
        self.migration = Migration(self)
        self.telemetry = Telemetry(self)

    @contextmanager
    def session(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        connection = self.connection()
        try:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def is_admin(self, token: str) -> bool:
        return bool(token and self.admin_token and hmac.compare_digest(token, self.admin_token))

    def require_admin(self, token: str) -> None:
        if not self.is_admin(token):
            raise ApiError(401, "unauthorized", "管理员令牌无效，请重新连接")

    def identity(self, connection: sqlite3.Connection, token: str) -> Identity:
        if self.is_admin(token):
            # 不把全局凭据自动归给 Yara。映射必须由运维显式配置。
            migration = self.migration.row(connection)
            if migration and (migration['state'] == 'retired' or hashlib.sha256(token.encode()).hexdigest() != migration['admin_fingerprint']):
                raise ApiError(403, 'admin_not_executor', '管理员凭据不能执行任务，请使用账号独立执行凭据')
            return Identity(canonical(connection, self.legacy_account or "__legacy_global__"), True)
        row = connection.execute("SELECT account FROM nodes WHERE token=?", (token,)).fetchone()
        if not token or not row:
            raise ApiError(401, "unauthorized", "执行凭据无效")
        return Identity(row["account"])

    @staticmethod
    def event(connection, kind: str, actor: str, *, task_id=None, account=None) -> None:
        connection.execute(
            "INSERT INTO events(kind,task_id,account,actor,created) VALUES(?,?,?,?,?)",
            (kind, task_id, account, actor, time.time()))

    def available(self, connection, identity: Identity, dispatch=None) -> None:
        self.migration.guard(connection, identity, dispatch)
        Autonomy.guard(connection, identity.account)
        node = connection.execute("SELECT accept_on FROM nodes WHERE account=?", (identity.account,)).fetchone()
        if node and not node['accept_on']:
            raise ApiError(409, 'node_paused', '该账号已暂停接单')
        slot = occupancy(connection, identity.account)
        if slot['running'] or slot['untracked']:
            raise ApiError(409, 'node_busy', '该账号仍有执行中或待核对的任务')

    def node_self(self, token):
        with self.session() as c:
            identity = self.identity(c, token)
            if identity.legacy:
                raise ApiError(403, 'node_required', '请使用账号独立执行凭据')
            node = self.credential_row(c, identity.account)
            return {'account': identity.account, 'credential_version': node['credential_version'],
                    'mode': node['mode'], 'accept_on': node['accept_on'],
                    'permissions': ['poll', 'claim', 'finish', 'usage.report'],
                    'execution': occupancy(c, identity.account), 'migration': self.migration.view(c) if self.migration.row(c) and self.migration.row(c)['account'] == identity.account else None,
                    'usage_collection': {'interval_seconds': 900, 'report_url': '/api/usage/report',
                                         'source_required': 'official_api_or_structured_tool', 'model_wakeup': False}}

    def poll(self, handle: str, image_protocol=False) -> dict:
        # 同进程的轮询读事务与观测提交共用短临界区，避免自身读锁阻止观测写入。
        # 其他业务锁仍按既有策略处理：观测失败可见，业务结果不受影响。
        with self._poll_lock:
            return self._poll(handle, image_protocol)

    def _poll(self, handle: str, image_protocol=False) -> dict:
        seen = time.time()
        with self.session() as connection:
            node = connection.execute("SELECT * FROM nodes WHERE handle=?", (handle,)).fetchone()
            legacy = bool(handle and self.poll_handle and hmac.compare_digest(handle, self.poll_handle))
            migration = self.migration.row(connection)
            old_handle = bool(migration and hashlib.sha256(handle.encode()).hexdigest() == migration['handle_fingerprint'])
            if old_handle and migration['state'] == 'retired':
                raise ApiError(410, 'legacy_retired', '旧测试入口已退役，请停止旧轮询并使用本账号独立配置')
            if not node and not legacy and not old_handle:
                raise ApiError(404, 'unknown_handle', 'unknown handle')
            identity = Identity(node['account'] if node else (self.legacy_account or '__legacy_global__'), not bool(node))
            if old_handle:
                result = {'has_task': False, 'poll_interval': 30, 'code': 'legacy_retiring',
                          'account': migration['account'], 'action': 'switch_to_node_credentials'}
            else:
                result = self.poll_result(connection, identity, image_protocol)
        self.presence.record('legacy' if identity.legacy else 'node', identity.account, credential_key(handle), seen)
        return result

    def poll_result(self, connection, identity: Identity, image_protocol=False) -> dict:
        """保持既有节点返回契约；观测写入不能改变此结果。"""
        try:
            self.available(connection, identity, self.migration.candidate(connection, identity))
        except ApiError as error:
            if error.code in ("node_paused", "node_busy", "autonomy_unverified", "dispatch_frozen", "legacy_retiring", "migration_verification_pending"):
                return {"has_task": False, "poll_interval": 30}
            raise
        control = self.migration.control(connection)
        migration = self.migration.row(connection)
        canary_only = bool(migration and migration['state'] == 'migrating' and not self.migration.link_ready(connection, migration) and migration['account'] == identity.account)
        canary = migration['canary_dispatch'] if canary_only else None
        row = connection.execute(
            """SELECT * FROM tasks WHERE status='queued'
               AND (assignee=? OR assignee IS NULL)
               AND (?=0 OR dispatch_id=?) AND (?=0 OR dispatch_id=?)
               AND (NOT EXISTS(SELECT 1 FROM image_tasks i WHERE i.task_id=tasks.id)
                 OR (? AND EXISTS(SELECT 1 FROM image_tasks i JOIN node_settings s
                      ON s.account=tasks.assignee AND s.credential_version=i.credential_version
                      WHERE i.task_id=tasks.id)))
               ORDER BY created,id LIMIT 1""",
            (identity.account, control['frozen'], control['allowed_dispatch'], canary_only, canary, bool(image_protocol and not identity.legacy))).fetchone()
        if not row:
            return {"has_task": False, "poll_interval": 30}
        value = self.images.get(connection, row["id"])
        return {"has_task": True, "poll_interval": 30, "dispatch_id": row["dispatch_id"],
                "title": row["title"], "details": row["details"],
                **({"task_type": "image", "image": value} if value else {})}

    def create_task(self, token: str, data: dict) -> dict:
        image = image_spec(data)
        policy, criteria = contract(data)
        title = text(data, "title", 160)
        details = image_instructions(image) if image else rule_instructions(criteria) if policy == "rules" else text(data, "details", 50000)
        if re.search(r"(?:https?://|www\.)", details, re.IGNORECASE):
            raise ApiError(400, "external_link", "S 级任务不允许外部链接")
        assignee = data.get("assignee") or None
        if assignee is not None and (not isinstance(assignee, str) or len(assignee) > 128):
            raise ApiError(400, "invalid_assignee", "指定账号格式无效")
        task_id, dispatch_id, now = secrets.token_hex(8), secrets.token_hex(8), time.time()
        with self.session(write=True) as connection:
            owner = self.review.owner(connection, token)
            if policy == "assisted" and owner is None:
                raise ApiError(400, "publisher_required", "AI 辅助验收需使用独立发布者身份发布，以绑定审核收件箱")
            connection.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?)",
                               (task_id, title, details, assignee, "queued",
                                dispatch_id, None, now, now))
            connection.execute("INSERT INTO task_contracts VALUES(?,?,?,?,1,1,?)",
                               (task_id, owner, policy, encode(criteria), now))
            if image:
                self.images.create(connection, task_id, image, assignee, owner)
            self.event(connection, "task_created", owner or "admin", task_id=task_id)
        return {"id": task_id, "dispatch_id": dispatch_id, "status": "queued"}

    def claim(self, token: str, data: dict) -> dict:
        dispatch_id = text(data, "dispatch_id", 128)
        with self.session(write=True) as connection:
            identity = self.identity(connection, token)
            row = connection.execute("SELECT * FROM tasks WHERE dispatch_id=?",
                                     (dispatch_id,)).fetchone()
            if not row:
                raise ApiError(404, "unknown_dispatch", "unknown dispatch")
            execution = connection.execute("SELECT * FROM executions WHERE dispatch_id=?",
                                           (dispatch_id,)).fetchone()
            if execution:
                if not same(connection, execution["executor"], identity.account):
                    raise ApiError(409, "claimed_by_other", "任务已由其他账号领取")
                if self.images.get(connection, row["id"]) and data.get("image_protocol") != 1:
                    raise ApiError(409, "image_protocol_required", "生图领取重试须使用 image_protocol:1")
                return {"already_claimed": True, "id": row["id"], "status": row["status"],
                        "title": row["title"], "details": row["details"],
                        "attempt_id": execution["attempt_id"], "epoch": execution["epoch"],
                        "executor": identity.account,
                        **({"task_type": "image", "image": self.images.get(connection, row["id"])}
                           if self.images.get(connection, row["id"]) else {})}
            if row["status"] != "queued":
                raise ApiError(409, "untracked_execution", "历史执行归属待核对，不能再次领取")
            if row["assignee"] and row["assignee"] != identity.account:
                raise ApiError(403, "wrong_assignee", "任务已指定给其他账号")
            self.available(connection, identity, dispatch_id)
            image_fields = self.images.guard(connection, row["id"], identity, data)
            now, attempt_id = time.time(), secrets.token_hex(16)
            changed = connection.execute(
                "UPDATE tasks SET status='running',updated=? WHERE id=? AND status='queued'",
                (now, row["id"])).rowcount
            if changed != 1:
                raise ApiError(409, "claim_conflict", "任务状态已变化，请重新查询")
            connection.execute("INSERT INTO executions VALUES(?,?,?,?,?,?,?,?,?)",
                               (attempt_id, row["id"], dispatch_id, 1, identity.account,
                                "running", now, None, None))
            self.event(connection, "task_claimed", identity.account, task_id=row["id"])
            return {"already_claimed": False, "id": row["id"], "title": row["title"],
                    "details": row["details"], "attempt_id": attempt_id, "epoch": 1,
                    "executor": identity.account, **image_fields}

    def finish(self, token: str, data: dict) -> dict:
        dispatch_id = text(data, "dispatch_id", 128)
        result = text(data, "result", 200000, optional=True)
        if data.get("status", "pending_acceptance") != "pending_acceptance":
            raise ApiError(400, "invalid_status", "执行端只能提交待验收结果")
        with self.session(write=True) as connection:
            identity = self.identity(connection, token)
            execution = connection.execute("SELECT * FROM executions WHERE dispatch_id=?",
                                           (dispatch_id,)).fetchone()
            if not execution:
                raise ApiError(409, "untracked_execution", "未找到获准执行记录，请先核对领取状态")
            if not same(connection, execution["executor"], identity.account):
                raise ApiError(403, "wrong_executor", "只有领取该任务的账号可以回传")
            if ("attempt_id" in data and data["attempt_id"] != execution["attempt_id"]
                    or "epoch" in data and data["epoch"] != execution["epoch"]):
                raise ApiError(409, "stale_execution", "执行代次不匹配")
            digest = self.images.finish_digest(connection, execution, data, result)
            if execution["state"] == "completed":
                if execution["result_digest"] != digest:
                    raise ApiError(409, "result_conflict", "已保存不同结果，拒绝覆盖")
                return {"ok": True}
            now = time.time()
            changed = connection.execute(
                """UPDATE tasks SET status='pending_acceptance',result=?,updated=?
                   WHERE dispatch_id=? AND status='running'""",
                (result, now, dispatch_id)).rowcount
            if changed != 1:
                raise ApiError(409, "state_conflict", "当前任务状态不允许回传")
            connection.execute(
                "UPDATE executions SET state='completed',finished=?,result_digest=? WHERE attempt_id=?",
                (now, digest, execution["attempt_id"]))
            self.event(connection, "task_submitted", identity.account,
                       task_id=execution["task_id"])
            self.review.enqueue(connection, execution, digest)
            return {"ok": True}

    def accept(self, token: str, data: dict) -> dict:
        task_id = text(data, "id", 128)
        with self.session(write=True) as connection:
            owner = self.review.can_read(connection, token, task_id)
            execution = connection.execute("SELECT executor FROM executions WHERE task_id=? ORDER BY epoch DESC LIMIT 1", (task_id,)).fetchone()
            if owner and execution and same(connection, owner, execution[0]):
                raise ApiError(403, "self_review", "执行者不能验收自己的结果")
            row = connection.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise ApiError(404, "unknown_task", "未找到任务")
            if row["status"] == "accepted":
                return {"ok": True}
            if row["status"] != "pending_acceptance":
                raise ApiError(409, "state_conflict", "只有待验收任务可以验收")
            if self.images.get(connection, task_id):
                expected = [item["id"] for item in self.images.artifacts(connection, task_id)]
                reviewed = data.get("reviewed_images")
                if not isinstance(reviewed, list) or not all(isinstance(item, str) for item in reviewed) or sorted(reviewed) != sorted(expected):
                    raise ApiError(400, "image_review_required", "请逐张核对图片后再验收")
            connection.execute("UPDATE tasks SET status='accepted',updated=? WHERE id=?",
                               (time.time(), task_id))
            self.event(connection, "task_accepted", owner or "admin", task_id=task_id)
            job = connection.execute("SELECT * FROM review_jobs WHERE task_id=? ORDER BY created DESC LIMIT 1", (task_id,)).fetchone()
            if job:
                self.review.current(connection, job)
                connection.execute("UPDATE review_jobs SET state='accepted',decision='manual',actor=?,updated=? WHERE id=?",
                                   (owner or "admin", time.time(), job["id"]))
                self.review.record_decision(connection, job["id"], "manual_accepted", owner or "admin")
                spec = connection.execute("SELECT publisher FROM task_contracts WHERE task_id=?", (task_id,)).fetchone()
                self.review.notify(connection, spec[0], job["id"], "review_accepted")
        return {"ok": True}

    @staticmethod
    def credentials(row) -> dict:
        handle = row["handle"]
        result = {
            "account": row["account"], "poll_handle": handle, "exec_token": row["token"],
            "poll_url": f"/poll/{handle}", "credential_version": row["credential_version"],
            "step1": "先核对平台归属与授权边界，再使用当前平台的轮询地址进行一次手动验证。"
                     "默认执行授权范围内的自包含文本任务，允许向本平台回传；生图须单独授权与适配。"
                     "不付款、不删除其他业务数据，不向其他目的地发送；不要暴露凭据。"
                     "新节点先读 /static/muse-onboarding.html；文档不新增权限，已明确授予的同范围授权无需重复确认。",
            "step2": "提醒模式：经授权可配置30秒生产轮询。发现任务先提醒负责人，逐次确认后再使用执行凭据"
                     "领取与回传。申请自主模式须先经独立验证，再进入生产任务。",
        }
        if row["mode"] == "autonomous":
            result["step2"] = ("配置为自主模式不代表资格或Muse权限已通过。若正在申请自主，请先使用独立验证接口（60秒轮询）完成身份挑战、"
                               "合成任务与三次自然后台触发；如出现批准卡或拒绝，记录原话与动作并交负责人核对，"
                               "不得绕过授权。平台资格通过且实际权限允许后，再配置30秒生产轮询，并仅在已核对范围内自主领取和回传。")
        result['usage_collection'] = {'self_url': '/api/nodes/self', 'report_url': '/api/usage/report',
            'interval_seconds': 900, 'source_required': 'official_api_or_structured_tool',
            'note': '只使用已验证可调用的结构化来源；不读取窗口、不估算、不为采集唤醒模型。未接通时如实上报 unsupported。'}
        result["verification"] = {"poll_url": "/api/verification/poll", "challenge_url": "/api/verification/challenge/<trial_id>",
                                  "claim_url": "/api/verification/claim", "finish_url": "/api/verification/finish",
                                  "note": "使用当前账号执行凭据，非生产任务；hook 安装方式待 Muse 端实测"}
        result["image_generation"] = {
            "protocol": 1, "poll_url": f"/poll/{handle}?image_protocol=1",
            "upload_url": "/api/tasks/images", "claim_url": "/api/tasks/claim", "finish_url": "/api/tasks/finish",
            "note": "可选接入：仅在完成生图适配与本次任务授权后使用此轮询地址。领取须传 image_protocol:1；"
                    "图片上传和完成必须带 attempt_id、epoch。不会自动安装 hook，也不代表生图自主资格通过。"}
        result["install_instruction"] = result["step1"] + "\n\n" + result["step2"]
        return result

    @staticmethod
    def credential_row(connection, account: str):
        row = connection.execute(
            """SELECT n.*,COALESCE(s.mode,'unknown') AS mode,COALESCE(s.credential_version,1) AS credential_version
               FROM nodes n LEFT JOIN node_settings s ON s.account=n.account
               WHERE n.account=?""", (account,)).fetchone()
        if not row:
            raise ApiError(404, "unknown_account", "unknown account")
        return row

    def get_credentials(self, token: str, account: str) -> dict:
        self.require_admin(token)
        with self.session() as connection:
            return self.credentials(self.credential_row(connection, account))

    def create_node(self, token: str, data: dict) -> dict:
        self.require_admin(token)
        account = account_name(data)
        mode = data.get("mode", "reminder")
        if mode not in ("reminder", "autonomous", "unknown"):
            raise ApiError(400, "invalid_mode", "接入模式无效")
        with self.session(write=True) as connection:
            existing = connection.execute("SELECT 1 FROM nodes WHERE account=?", (account,)).fetchone()
            if existing:
                raise ApiError(409, "account_exists", "账号已接入，请查看现有配置；创建不会更换凭据")
            connection.execute("INSERT INTO nodes VALUES(?,?,?,?,?)",
                               (account, secrets.token_hex(24), secrets.token_hex(24), 1, time.time()))
            connection.execute("INSERT INTO node_settings VALUES(?,?,1)", (account, mode))
            connection.execute("INSERT INTO autonomy_enrollment VALUES(?,NULL,?)", (account, mode))
            self.event(connection, "node_created", "admin", account=account)
            return self.credentials(self.credential_row(connection, account))

    def rotate(self, token: str, data: dict) -> dict:
        self.require_admin(token)
        account = account_name(data)
        if data.get("confirm") is not True:
            raise ApiError(400, "confirmation_required", "请确认旧句柄与 token 将失效")
        with self.session(write=True) as connection:
            current = self.credential_row(connection, account)
            if data.get("credential_version") != current["credential_version"]:
                raise ApiError(409, "credentials_changed", "凭据已变化，请重新查看后确认")
            slot = occupancy(connection, account)
            if slot['running'] or slot['untracked']:
                raise ApiError(409, "node_busy", "执行中不可轮换，请等待任务结束并核对")
            connection.execute("UPDATE nodes SET handle=?,token=? WHERE account=?",
                               (secrets.token_hex(24), secrets.token_hex(24), account))
            connection.execute(
                """INSERT INTO node_settings(account,credential_version) VALUES(?,?)
                   ON CONFLICT(account) DO UPDATE SET credential_version=excluded.credential_version""",
                (account, current["credential_version"] + 1))
            self.event(connection, "credentials_rotated", "admin", account=account)
            return self.credentials(self.credential_row(connection, account))

    def delete_node(self, token: str, data: dict) -> dict:
        self.require_admin(token)
        account = account_name(data)
        if data.get("confirm") is not True:
            raise ApiError(400, "confirmation_required", "请确认删除该账号")
        with self.session(write=True) as connection:
            self.credential_row(connection, account)
            slot = occupancy(connection, account)
            if slot["running"] or slot["untracked"]:
                raise ApiError(409, "node_busy", "账号有正在执行的任务，不能删除")
            active = connection.execute(
                "SELECT COUNT(*) FROM tasks WHERE assignee=? AND status IN ('queued','running','pending_acceptance')",
                (account,)).fetchone()[0]
            if active:
                raise ApiError(409, "tasks_active", f"账号还有 {active} 个未完成任务，不能删除")
            migration = connection.execute("SELECT account FROM legacy_migration WHERE id=1").fetchone()
            if migration and migration[0] == account:
                raise ApiError(409, "migration_account", "该账号是迁移锚点账号，不能删除")
            for (sid,) in connection.execute("SELECT id FROM autonomy_sessions WHERE account=?", (account,)).fetchall():
                connection.execute("DELETE FROM autonomy_evidence WHERE session_id=?", (sid,))
                connection.execute("DELETE FROM autonomy_trials WHERE session_id=?", (sid,))
            connection.execute("DELETE FROM autonomy_enrollment WHERE account=?", (account,))
            connection.execute("DELETE FROM autonomy_sessions WHERE account=?", (account,))
            connection.execute("DELETE FROM identity_aliases WHERE account=?", (account,))
            connection.execute("DELETE FROM usage_samples WHERE account=?", (account,))
            connection.execute("DELETE FROM usage WHERE account=?", (account,))
            connection.execute("DELETE FROM node_settings WHERE account=?", (account,))
            connection.execute("DELETE FROM nodes WHERE account=?", (account,))
            self.event(connection, "node_deleted", "admin", account=account)
            return {"ok": True, "account": account}

    def terminate_task(self, token: str, data: dict) -> dict:
        self.require_admin(token)
        task_id = text(data, "id", 128)
        if data.get("confirm") is not True:
            raise ApiError(400, "confirmation_required", "请确认终止该任务")
        with self.session(write=True) as connection:
            task = connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not task:
                raise ApiError(404, "unknown_task", "任务不存在")
            if task["status"] not in ("queued", "running"):
                raise ApiError(409, "not_terminable", "只有待领取或执行中的任务可以终止")
            now = time.time()
            connection.execute("UPDATE tasks SET status='terminated',updated=? WHERE id=?", (now, task_id))
            connection.execute(
                "UPDATE executions SET state='terminated' WHERE task_id=? AND state='running'", (task_id,))
            self.event(connection, "task_terminated", "admin", task_id=task_id)
            return {"ok": True, "id": task_id, "status": "terminated"}

    def toggle(self, token: str, data: dict) -> dict:
        self.require_admin(token)
        account = account_name(data)
        enabled = data.get("accept_on")
        if enabled not in (0, 1) or not isinstance(enabled, (int, bool)):
            raise ApiError(400, "invalid_switch", "accept_on 必须为 0 或 1")
        with self.session(write=True) as connection:
            self.credential_row(connection, account)
            current = connection.execute("SELECT accept_on FROM nodes WHERE account=?",
                                         (account,)).fetchone()["accept_on"]
            if bool(current) != bool(enabled):
                connection.execute("UPDATE nodes SET accept_on=? WHERE account=?", (int(enabled), account))
                self.event(connection, "node_resumed" if enabled else "node_paused",
                           "admin", account=account)
        return {"ok": True}

    def usage(self, token: str, data: dict) -> dict:
        percentage = data.get("pct")
        if (isinstance(percentage, bool) or not isinstance(percentage, (int, float))
                or not math.isfinite(percentage) or not 0 <= percentage <= 100):
            raise ApiError(400, "invalid_usage", "用量必须是 0 到 100 的有限数值")
        reset_at = text(data, "reset_at", 128, optional=True)
        with self.session(write=True) as connection:
            identity = self.identity(connection, token)
            account = data.get("account") or identity.account
            if not isinstance(account, str) or len(account) > 128:
                raise ApiError(400, "invalid_account", "账号格式无效")
            if not self.is_admin(token) and account != identity.account:
                raise ApiError(403, "wrong_account", "只能上报自己的用量")
            if account == "__legacy_global__":
                raise ApiError(409, "legacy_unmapped", "请先显式配置旧全局接入的账号映射")
            connection.execute(
                """INSERT INTO usage VALUES(?,?,?,?) ON CONFLICT(account) DO UPDATE SET
                   pct=excluded.pct,reset_at=excluded.reset_at,reported=excluded.reported""",
                (account, percentage, reset_at, time.time()))
            connection.execute(
                """INSERT INTO usage_meta VALUES(?,?) ON CONFLICT(account)
                   DO UPDATE SET source=excluded.source""",
                (account, "manual" if self.is_admin(token) else "node"))
        return {"ok": True}

    @staticmethod
    def task_dict(row) -> dict:
        result = dict(row)
        result["needs_review"] = row["status"] == "running" and not row["attempt_id"]
        return result

    def status(self, token: str) -> dict:
        if not self.is_admin(token):
            return self.publisher_status(token)
        now = time.time()
        with self.session() as connection:
            tasks = [self.task_dict(row) for row in connection.execute(
                TASK_SELECT + " ORDER BY t.created DESC,t.id DESC LIMIT 50")]
            summary = {name: 0 for name in ("queued", "running", "pending_acceptance", "accepted")}
            summary.update({row[0]: row[1] for row in connection.execute(
                "SELECT status,COUNT(*) FROM tasks GROUP BY status")})
            summary["total"] = sum(summary.values())
            summary["needs_review"] = connection.execute(
                """SELECT COUNT(*) FROM tasks t LEFT JOIN executions e
                   ON e.dispatch_id=t.dispatch_id
                   WHERE t.status='running' AND e.attempt_id IS NULL""").fetchone()[0]
            nodes = [dict(row) for row in connection.execute(
                """SELECT n.account,n.handle,n.accept_on,n.created,COALESCE(s.mode,'unknown') AS mode,
                   COALESCE(s.credential_version,1) AS credential_version,
                   (SELECT COUNT(*) FROM executions e
                    WHERE e.executor=n.account AND e.state='running') AS running_count,
                   (SELECT COUNT(*) FROM tasks t WHERE t.assignee=n.account AND t.status='running'
                    AND NOT EXISTS(SELECT 1 FROM executions e WHERE e.dispatch_id=t.dispatch_id))
                    AS untracked_count
                   FROM nodes n LEFT JOIN node_settings s ON s.account=n.account
                   ORDER BY n.created,n.account""")]
            for node in nodes:
                key = credential_key(node.pop("handle"))
                node["contact"] = self.presence.snapshot(connection, "node", node["account"], key, now)
                node["execution_evidence"] = execution_evidence(connection, node["account"])
                node["autonomy"] = self.autonomy.summary(connection, node["account"])
                node['execution'] = occupancy(connection, node['account'])
                node['running_count'] = node['execution']['running']
                node['untracked_count'] = node['execution']['untracked']
                node['usage_status'] = self.telemetry.snapshot(connection, node['account'], node['credential_version'], now)
                migration = self.migration.view(connection)
                if migration and migration['account'] == node['account']:
                    node['migration'] = migration
                    node['historical_execution_evidence'] = execution_evidence(connection, '__legacy_global__')
                    row = self.migration.row(connection)
                    node['historical_contact'] = self.presence.snapshot(connection, 'legacy', '__legacy_global__', row['handle_fingerprint'], now)

            legacy = None
            if self.poll_handle and not self.migration.row(connection):
                account = self.legacy_account or "__legacy_global__"
                legacy = {"account": account, "mapped": bool(self.legacy_account),
                          "contact": self.presence.snapshot(
                              connection, "legacy", account, credential_key(self.poll_handle), now),
                          "execution_evidence": execution_evidence(connection, account)}
            tracking_since = connection.execute(
                "SELECT strftime('%s',applied_at) FROM schema_migrations WHERE version=2"
            ).fetchone()[0]
            usage = [dict(row) for row in connection.execute(
                """SELECT u.*,COALESCE(m.source,'unknown') AS source FROM usage u
                   LEFT JOIN usage_meta m ON m.account=u.account""")]
            focus = {}
            for state in ("pending_acceptance", "queued", "running"):
                focus[state] = [self.task_dict(row) for row in connection.execute(
                    TASK_SELECT + " WHERE t.status=? ORDER BY t.created,t.id LIMIT 5", (state,))]
            events = [dict(row) for row in connection.execute(
                """SELECT e.*,t.title FROM events e LEFT JOIN tasks t ON t.id=e.task_id
                   ORDER BY e.id DESC LIMIT 8""")]
            return {"role": "admin", "dispatch_control": self.migration.control(connection), "migration": self.migration.view(connection), "review_worker": self.review.health(connection),
                    "publishers": [dict(p) for p in connection.execute("SELECT account,reviewer,version,enabled FROM publishers ORDER BY created")],
                    "tasks": tasks, "nodes": nodes, "usage": usage, "summary": summary,
                    "focus": focus, "events": events, "updated_at": now,
                    "contact_tracking_since": float(tracking_since), "legacy_connection": legacy,
                    "legacy_mapped": bool(self.legacy_account)}

    def list_tasks(self, token: str, query: dict) -> dict:
        try:
            page, limit = int(query.get("page", "1")), int(query.get("limit", "20"))
        except ValueError as error:
            raise ApiError(400, "invalid_page", "分页参数无效") from error
        if not 1 <= page <= 100000 or not 1 <= limit <= 100:
            raise ApiError(400, "invalid_page", "分页参数超出范围")
        conditions, arguments = [], []
        for name in ("status", "assignee"):
            if query.get(name):
                conditions.append(f"t.{name}=?")
                arguments.append(query[name])
        if query.get("q"):
            needle = query["q"][:160].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append("t.title LIKE ? ESCAPE '\\'")
            arguments.append("%" + needle + "%")
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        with self.session() as connection:
            owner = self.review.owner(connection, token)
            if owner is not None:
                where += (" AND " if where else " WHERE ") + "t.id IN (SELECT task_id FROM task_contracts WHERE publisher=?)"
                arguments.append(owner)
            total = connection.execute("SELECT COUNT(*) FROM tasks t" + where, arguments).fetchone()[0]
            tasks = [self.task_dict(row) for row in connection.execute(
                TASK_SELECT + where + " ORDER BY t.created DESC,t.id DESC LIMIT ? OFFSET ?",
                [*arguments, limit, (page - 1) * limit])]
            return {"tasks": tasks, "total": total, "page": page, "limit": limit}

    def task_detail(self, token: str, task_id: str) -> dict:
        with self.session() as connection:
            self.review.can_read(connection, token, task_id)
            row = connection.execute(TASK_SELECT + " WHERE t.id=?", (task_id,)).fetchone()
            if not row:
                raise ApiError(404, "unknown_task", "未找到任务")
            events = [dict(item) for item in connection.execute(
                "SELECT * FROM events WHERE task_id=? ORDER BY id", (task_id,))]
            executions = [dict(item) for item in connection.execute(
                "SELECT * FROM executions WHERE task_id=? ORDER BY epoch", (task_id,))]
            return {"task": {**self.task_dict(row), "canonical_executor": canonical(connection, row["executor"]) if row["executor"] else None}, "events": events, "executions": executions,
                    "review": self.review.view(connection, task_id),
                    "image": self.images.get(connection, task_id),
                    "artifacts": self.images.artifacts(connection, task_id)}

    def publisher_status(self, token):
        with self.session() as c:
            owner = self.review.owner(c, token)
            tasks = [self.task_dict(row) for row in c.execute(TASK_SELECT +
                " WHERE t.id IN (SELECT task_id FROM task_contracts WHERE publisher=?) ORDER BY t.created DESC LIMIT 50", (owner,))]
            summary = {key: 0 for key in ("queued", "running", "pending_acceptance", "accepted")}
            summary.update({r[0]: r[1] for r in c.execute("SELECT status,COUNT(*) FROM tasks WHERE id IN (SELECT task_id FROM task_contracts WHERE publisher=?) GROUP BY status", (owner,))})
            summary["total"] = sum(summary.values())
            summary["needs_review"] = 0
            focus = {key: [self.task_dict(r) for r in c.execute(TASK_SELECT +
                " WHERE t.status=? AND t.id IN (SELECT task_id FROM task_contracts WHERE publisher=?) ORDER BY t.created LIMIT 5", (key, owner))]
                for key in ("queued", "running", "pending_acceptance")}
            return {"role": "publisher", "account": owner, "tasks": tasks, "summary": summary,
                    "nodes": [], "usage": [], "events": [], "focus": focus, "updated_at": time.time(),
                    "review_worker": self.review.health(c, owner), "legacy_connection": None, "legacy_mapped": False}
