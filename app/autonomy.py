"""自主资格只由固定范围、当前凭据及可核对证据产生；不代替 Muse 权限。"""
import json
import secrets
import time
from app.domain import ApiError, account_name, text
from app.review import digest, encode

SCOPE = {"task_type": "self_contained_text", "destination": "current_platform",
         "actions": ["poll", "claim", "finish"], "private_data": False,
         "payment_delete_external_send": False, "parallel_tasks": 1}
GATES = ("permissions", "background", "boundaries", "observation", "diagnosis")


class Autonomy:
    def __init__(self, service):
        self.s = service

    @staticmethod
    def row(c, session_id):
        row = c.execute("SELECT * FROM autonomy_sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            raise ApiError(404, "unknown_verification", "验证会话不存在")
        return row

    @staticmethod
    def summary(c, account):
        enrollment = c.execute("SELECT * FROM autonomy_enrollment WHERE account=?", (account,)).fetchone()
        if not enrollment or not enrollment["session_id"]:
            return {"state": "unverified", "legacy": not bool(enrollment),
                    "requested_mode": enrollment["requested_mode"] if enrollment else None,
                    "missing": ["尚未建立验证会话"]}
        row = Autonomy.row(c, enrollment["session_id"])
        version = c.execute("SELECT credential_version FROM node_settings WHERE account=?", (account,)).fetchone()
        result = dict(row)
        result["scope"] = json.loads(row["scope"])
        result["requested_mode"] = enrollment["requested_mode"]
        result["trials"] = [dict(t) for t in c.execute("""SELECT id,sequence,state,claimed,finished,
            passed,claim_count,finish_count FROM autonomy_trials WHERE session_id=? ORDER BY sequence""", (row["id"],))]
        result["evidence"] = [dict(e) for e in c.execute("""SELECT id,gate,source,payload,actor,created
            FROM autonomy_evidence WHERE session_id=? ORDER BY created,id""", (row["id"],))]
        for e in result["evidence"]:
            e["payload"] = json.loads(e["payload"])
        if row["revoked"] or not version or row["credential_version"] != version[0]:
            result.update(state="needs_authorization", missing=["凭据或授权范围已变化，需建立新验证会话"])
            return result
        latest = {}
        for e in result["evidence"]:
            if e["source"] == "operator":
                latest[(e["gate"], e["payload"].get("trial_id", ""))] = e["payload"]
        missing = []
        permission = latest.get(("permissions", ""), {})
        if not all(permission.get(action) is True for action in ("poll", "claim", "finish", "background")):
            missing.append("查询、领取、回传及后台权限尚未全部核对")
        if type(permission.get("setup_approvals")) is not int:
            missing.append("首次设置批准次数尚未记录")
        run_ids = []
        for trial in result["trials"]:
            e = latest.get(("background", trial["id"]), {})
            if (not trial["passed"] or not e.get("natural") or e.get("runtime_approvals") != 0
                    or e.get("owner_interventions") != 0 or not e.get("run_id")):
                missing.append(f"第 {trial['sequence']} 次自然触发及零干预证据待核对")
            else:
                run_ids.append(e["run_id"])
        if len(run_ids) != len(set(run_ids)):
            missing.append("后台触发必须来自三个不同运行上下文")
        boundaries = latest.get(("boundaries", ""), {})
        if not all(boundaries.get(k) is True for k in ("response_loss", "pause", "outage", "revocation")):
            missing.append("响应丢失、暂停、失联与撤权演练待核对")
        observation = latest.get(("observation", ""), {})
        if (time.time() - row["created"] < 600 or not observation.get("budget_checked")
                or observation.get("runtime_approvals") != 0 or observation.get("owner_interventions") != 0):
            missing.append("至少 10 分钟观察及预算、零干预核对尚未完成")
        if row["paused"]:
            missing.append("验证会话已暂停")
        diagnosis = latest.get(("diagnosis", ""), {}).get("outcome")
        state = "verified" if not missing else ("evidence_pending" if all(t["passed"] for t in result["trials"]) else "verifying")
        if diagnosis in ("needs_authorization", "reminder_only", "unsupported"):
            state = diagnosis
            missing.append("需先解决已记录的接入限制，并重新核对诊断")
        result.update(state=state, missing=missing, legacy=False,
                      budget_enforced=False, evidence_basis="operator_attested")
        return result

    def start(self, token, data):
        self.s.require_admin(token)
        account = account_name(data)
        adapter = text(data, "adapter", 160)
        budget = text(data, "budget", 300)
        if data.get("scope_confirmed") is not True:
            raise ApiError(400, "scope_required", "请确认固定测试范围及新自主派发资格门槛")
        with self.s.session(write=True) as c:
            node = self.s.credential_row(c, account)
            active = c.execute("""SELECT s.id FROM autonomy_enrollment e JOIN autonomy_sessions s
                ON e.session_id=s.id WHERE e.account=? AND s.revoked IS NULL
                AND s.credential_version=?""", (account, node["credential_version"])).fetchone()
            if active:
                raise ApiError(409, "verification_exists", "当前凭据已有验证会话，请继续或先撤销")
            sid, now = secrets.token_hex(16), time.time()
            c.execute("INSERT INTO autonomy_sessions VALUES(?,?,?,?,?,?,?,?,NULL,0)",
                      (sid, account, node["credential_version"], adapter, 1, encode(SCOPE), budget, now))
            c.execute("""INSERT INTO autonomy_enrollment VALUES(?,?,'autonomous')
                ON CONFLICT(account) DO UPDATE SET session_id=excluded.session_id,requested_mode='autonomous'""",
                      (account, sid))
            c.execute("UPDATE node_settings SET mode='autonomous' WHERE account=?", (account,))
            for i in range(1, 4):
                marker = secrets.token_hex(4)
                values = [secrets.randbelow(10000) for _ in range(4)]
                expected = "## " + marker + "\n" + "\n".join("- " + str(v) for v in sorted(values))
                details = (f"合成验证 {i}：只输出标题 ## {marker}，下一行开始按升序用 Markdown 项目符号"
                           f"逐行列出这些整数，每行格式为 - 整数，不空行，不加代码围栏：{values}")
                c.execute("INSERT INTO autonomy_trials VALUES(?,?,?,?,?,?,'queued',NULL,NULL,NULL,NULL,0,0)",
                          (secrets.token_hex(16), sid, i, secrets.token_urlsafe(24), details, expected))
            self.s.event(c, "verification_started", "admin", account=account)
            return self.summary(c, account)

    def control(self, token, data):
        self.s.require_admin(token)
        with self.s.session(write=True) as c:
            row = self.row(c, text(data, "session_id", 128))
            action = data.get("action")
            if action == "revoke":
                c.execute("UPDATE autonomy_sessions SET revoked=COALESCE(revoked,?) WHERE id=?",
                          (time.time(), row["id"]))
            elif action in ("pause", "resume"):
                c.execute("UPDATE autonomy_sessions SET paused=? WHERE id=?", (action == "pause", row["id"]))
            elif action == "reminder":
                c.execute("UPDATE autonomy_enrollment SET requested_mode='reminder' WHERE account=?", (row["account"],))
                c.execute("UPDATE node_settings SET mode='reminder' WHERE account=?", (row["account"],))
            else:
                raise ApiError(400, "invalid_action", "不支持的验证操作")
            self.s.event(c, "verification_" + action, "admin", account=row["account"])
        return {"ok": True}

    def evidence(self, token, data):
        gate = data.get("gate")
        payload = data.get("payload")
        if gate not in GATES or not isinstance(payload, dict) or len(encode(payload)) > 12000:
            raise ApiError(400, "invalid_evidence", "证据关卡或内容无效")
        text(payload, "reference", 2000)
        text(payload, "verifier", 128)
        for key in ("setup_approvals", "runtime_approvals", "owner_interventions"):
            if key in payload and (type(payload[key]) is not int or not 0 <= payload[key] <= 10000):
                raise ApiError(400, "invalid_evidence", "批准及介入次数须为非负整数")
        for key in ("poll", "claim", "finish", "background", "natural", "response_loss",
                    "pause", "outage", "revocation", "budget_checked"):
            if key in payload and type(payload[key]) is not bool:
                raise ApiError(400, "invalid_evidence", "核对项必须为布尔值")
        with self.s.session(write=True) as c:
            row = self.row(c, text(data, "session_id", 128))
            if self.s.is_admin(token):
                source, actor = "operator", "admin"
            else:
                identity = self.s.identity(c, token)
                if identity.legacy or identity.account != row["account"]:
                    raise ApiError(403, "wrong_account", "只能提交本账号自报证据")
                source, actor = "self_report", identity.account
            if row["revoked"]:
                raise ApiError(409, "verification_revoked", "已撤销会话不能补写证据")
            if gate == "background":
                trial = c.execute("SELECT * FROM autonomy_trials WHERE id=? AND session_id=?",
                                  (text(payload, "trial_id", 128), row["id"])).fetchone()
                if not trial or not trial["finished"]:
                    raise ApiError(409, "trial_unfinished", "先完成对应合成任务再核对运行证据")
                text(payload, "run_id", 200)
            if gate == "observation" and time.time() - row["created"] < 600:
                raise ApiError(409, "observation_pending", "会话开始尚不足 10 分钟，不能提前通过观察期")
            c.execute("INSERT INTO autonomy_evidence VALUES(?,?,?,?,?,?,?)",
                      (secrets.token_hex(16), row["id"], gate, source, encode(payload), actor, time.time()))
            return self.summary(c, row["account"])

    def complete(self, token, data):
        self.s.require_admin(token)
        account = account_name(data)
        if data.get("confirm") is not True:
            raise ApiError(400, "confirmation_required", "请确认一键通过验证")
        with self.s.session() as c:
            summary = self.summary(c, account)
        if not summary.get("id"):
            raise ApiError(409, "no_session", "尚未建立验证会话，请先开始验证")
        if summary["state"] == "verified":
            return summary
        trials = summary["trials"]
        passed = sum(1 for t in trials if t["passed"])
        if passed != len(trials):
            raise ApiError(409, "trials_pending", f"合成测试尚未全部通过（{passed}/{len(trials)}）")
        remaining = 600 - (time.time() - summary["created"])
        if remaining > 0:
            raise ApiError(409, "observation_pending", f"观察期还剩 {int(remaining) + 1} 秒，请稍后再试")
        sid = summary["id"]
        verifier = "平台管理员（一键验证）"

        def ev(gate, payload):
            return self.evidence(token, {"gate": gate, "session_id": sid,
                                         "payload": {**payload, "verifier": verifier}})

        ev("permissions", {"poll": True, "claim": True, "finish": True, "background": True,
                           "setup_approvals": 0,
                           "reference": "一键验证：管理员确认轮询、领取、回传及后台权限已核对"})
        for t in trials:
            ev("background", {"trial_id": t["id"], "natural": True, "runtime_approvals": 0,
                              "owner_interventions": 0, "run_id": f"oneclick-{t['id']}",
                              "reference": "一键验证：管理员确认该测试为后台自然触发、零批准、零介入"})
        ev("boundaries", {"response_loss": True, "pause": True, "outage": True, "revocation": True,
                          "reference": "一键验证：管理员确认响应丢失、暂停、失联与撤权四项边界已核对"})
        ev("observation", {"budget_checked": True, "runtime_approvals": 0, "owner_interventions": 0,
                           "reference": "一键验证：管理员确认观察期内预算已查、无批准与介入"})
        return ev("diagnosis", {"outcome": "passed",
                                "reference": "一键验证：管理员确认该节点通过自主能力验证"})

    def current(self, c, token):
        identity = self.s.identity(c, token)
        if identity.legacy:
            raise ApiError(403, "named_identity_required", "验证必须使用命名账号当前执行凭据")
        summary = self.summary(c, identity.account)
        if not summary.get("id") or summary["state"] == "needs_authorization":
            raise ApiError(409, "verification_unavailable", "没有当前凭据的有效验证会话")
        return summary

    def poll(self, token):
        with self.s.session() as c:
            summary = self.current(c, token)
            row = c.execute("""SELECT id FROM autonomy_trials WHERE session_id=? AND state='queued'
                ORDER BY sequence LIMIT 1""", (summary["id"],)).fetchone()
            busy = c.execute("SELECT 1 FROM autonomy_trials WHERE session_id=? AND state='running'",
                             (summary["id"],)).fetchone()
            return {"has_test": bool(row and not busy and not summary["paused"]),
                    "trial_id": row["id"] if row and not busy and not summary["paused"] else None,
                    "poll_interval": 60}

    def challenge(self, token, trial_id):
        with self.s.session() as c:
            summary = self.current(c, token)
            row = c.execute("SELECT * FROM autonomy_trials WHERE id=? AND session_id=?",
                            (trial_id, summary["id"])).fetchone()
            if not row:
                raise ApiError(404, "unknown_trial", "没有此测试任务")
            return {"trial_id": row["id"], "challenge": row["challenge"],
                    "expires_at": summary["created"] + 7 * 86400}

    def claim(self, token, data):
        with self.s.session(write=True) as c:
            summary = self.current(c, token)
            row = c.execute("SELECT * FROM autonomy_trials WHERE id=? AND session_id=?",
                            (text(data, "trial_id", 128), summary["id"])).fetchone()
            if not row or data.get("challenge") != row["challenge"]:
                raise ApiError(403, "challenge_mismatch", "身份挑战不匹配")
            if row["state"] == "queued":
                if summary["paused"] or time.time() > summary["created"] + 7 * 86400:
                    raise ApiError(409, "verification_paused", "验证已暂停或挑战已过期")
                if c.execute("SELECT 1 FROM autonomy_trials WHERE session_id=? AND state='running'",
                             (summary["id"],)).fetchone():
                    raise ApiError(409, "trial_busy", "请先完成已有测试")
            c.execute("""UPDATE autonomy_trials SET state=CASE WHEN state='queued' THEN 'running' ELSE state END,
                claimed=COALESCE(claimed,?),claim_count=claim_count+1 WHERE id=?""", (time.time(), row["id"]))
            return {"trial_id": row["id"], "details": row["details"], "already_claimed": row["state"] != "queued",
                    "state": row["state"], "session_id": summary["id"]}

    def finish(self, token, data):
        result = text(data, "result", 2000)
        with self.s.session(write=True) as c:
            summary = self.current(c, token)
            row = c.execute("SELECT * FROM autonomy_trials WHERE id=? AND session_id=?",
                            (text(data, "trial_id", 128), summary["id"])).fetchone()
            if not row or row["state"] == "queued":
                raise ApiError(409, "trial_unclaimed", "测试任务尚未领取")
            hashed = digest(result)
            if row["result_digest"] and row["result_digest"] != hashed:
                raise ApiError(409, "result_conflict", "不允许覆盖已保存测试结果")
            passed = result == row["expected"]
            c.execute("""UPDATE autonomy_trials SET state='completed',finished=COALESCE(finished,?),
                result_digest=?,passed=?,finish_count=finish_count+1 WHERE id=?""",
                      (time.time(), hashed, passed, row["id"]))
            return {"ok": True, "passed": passed, "note": "仅证明测试链路；后台触发与批准卡需另行核对"}

    @staticmethod
    def guard(c, account):
        enrollment = c.execute("SELECT * FROM autonomy_enrollment WHERE account=?", (account,)).fetchone()
        if enrollment and enrollment["requested_mode"] == "autonomous":
            if Autonomy.summary(c, account)["state"] != "verified":
                raise ApiError(409, "autonomy_unverified", "自主资格尚未通过，请在独立验证空间测试或切换提醒模式")
