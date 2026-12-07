import time
from tests.support import HTTPCase


class AutonomyTests(HTTPCase):
    def start_verification(self):
        node = self.node()
        status, session = self.request("POST", "/api/verification/start",
            {"account": node["account"], "adapter": "synthetic-test-v1",
             "budget": "测试预算由负责人核对", "scope_confirmed": True}, self.admin)
        self.assertEqual(status, 200, session)
        return node, session

    def complete(self, node, trial):
        status, challenge = self.request("GET", "/api/verification/challenge/" + trial["id"], token=node["exec_token"])
        self.assertEqual(status, 200, challenge)
        self.assertEqual(self.request("POST", "/api/verification/claim", challenge, node["exec_token"])[0], 200)
        with self.app.service.session() as c:
            result = c.execute("SELECT expected FROM autonomy_trials WHERE id=?", (trial["id"],)).fetchone()[0]
        payload = {"trial_id": trial["id"], "result": result}
        for _ in range(2):
            self.assertEqual(self.request("POST", "/api/verification/finish", payload, node["exec_token"])[0], 200)
        return challenge, payload

    def evidence(self, session, gate, payload, token=None):
        return self.request("POST", "/api/verification/evidence",
            {"session_id": session["id"], "gate": gate,
             "payload": {"reference": "本地合成测试证据", "verifier": "test operator", **payload}}, token or self.admin)

    def test_new_autonomous_label_does_not_open_production_execution(self):
        status, node = self.request("POST", "/api/nodes", {"account": "autonomous", "mode": "autonomous"}, self.admin)
        self.assertEqual(status, 200)
        self.assertIn("正在申请", node["step2"])
        task = self.task()
        self.assertFalse(self.request("GET", node["poll_url"])[1]["has_task"])
        self.assertEqual(self.claim(task, node["exec_token"])[0], 409)

    def test_verification_isolated_identity_and_retry(self):
        node, session = self.start_verification()
        other = self.node("other")
        trial = session["trials"][0]
        self.assertEqual(self.request("GET", "/api/verification/challenge/" + trial["id"], token=other["exec_token"])[0], 409)
        challenge, payload = self.complete(node, trial)
        self.assertTrue(self.request("POST", "/api/verification/claim", challenge, node["exec_token"])[1]["already_claimed"])
        self.assertEqual(self.request("POST", "/api/verification/finish", {**payload, "result": "different"}, node["exec_token"])[0], 409)
        self.assertEqual(self.request("GET", "/api/tasks", token=self.admin)[1]["total"], 0)
        self.assertEqual(self.request("GET", "/api/verification/poll", token=self.admin)[0], 403)

    def test_self_report_cannot_prove_zero_approval_and_observation_cannot_be_backdated(self):
        node, session = self.start_verification()
        for trial in session["trials"]:
            self.complete(node, trial)
            status, current = self.evidence(session, "background", {
                "trial_id": trial["id"], "natural": True, "run_id": trial["id"],
                "runtime_approvals": 0, "owner_interventions": 0}, node["exec_token"])
            self.assertEqual(status, 200)
            self.assertNotEqual(current["state"], "verified")
        self.assertEqual(self.evidence(session, "observation", {"budget_checked": True})[0], 409)

    def test_qualified_scope_requires_every_gate_and_rotation_invalidates(self):
        node, session = self.start_verification()
        for trial in session["trials"]:
            self.complete(node, trial)
            self.evidence(session, "background", {"trial_id": trial["id"], "natural": True, "run_id": trial["id"],
                "runtime_approvals": 0, "owner_interventions": 0})
        self.evidence(session, "permissions", {"poll": True, "claim": True, "finish": True, "background": True, "setup_approvals": 1})
        self.evidence(session, "boundaries", {"response_loss": True, "pause": True, "outage": True, "revocation": True})
        with self.app.service.session(write=True) as c:
            c.execute("UPDATE autonomy_sessions SET created=? WHERE id=?", (time.time()-90000, session["id"]))
        status, current = self.evidence(session, "observation", {"budget_checked": True, "runtime_approvals": 0, "owner_interventions": 0})
        self.assertEqual(status, 200)
        self.assertEqual(current["state"], "verified")
        self.assertEqual(self.request("POST", "/api/nodes/rotate", {"account": node["account"], "credential_version": 1, "confirm": True}, self.admin)[0], 200)
        current = self.request("GET", "/api/status", token=self.admin)[1]["nodes"][0]["autonomy"]
        self.assertEqual(current["state"], "needs_authorization")

    def test_qualification_revocation_never_interrupts_existing_production_finish(self):
        node = self.node()
        task = self.task()
        self.claim(task, node["exec_token"])
        status, session = self.request("POST", "/api/verification/start",
            {"account": node["account"], "adapter": "v1", "budget": "manual", "scope_confirmed": True}, self.admin)
        self.assertEqual(status, 200)
        self.request("POST", "/api/verification/control", {"session_id": session["id"], "action": "revoke"}, self.admin)
        self.assertEqual(self.finish(task, node["exec_token"])[0], 200)
        self.assertEqual(self.task_state(task)["status"], "pending_acceptance")

    def test_pause_allows_test_finish_but_no_new_claim(self):
        node, session = self.start_verification()
        trial = session["trials"][0]
        _, challenge = self.request("GET", "/api/verification/challenge/" + trial["id"], token=node["exec_token"])
        self.request("POST", "/api/verification/claim", challenge, node["exec_token"])
        self.request("POST", "/api/verification/control", {"session_id": session["id"], "action": "pause"}, self.admin)
        self.complete(node, trial)
        self.assertFalse(self.request("GET", "/api/verification/poll", token=node["exec_token"])[1]["has_test"])
        _, challenge2 = self.request("GET", "/api/verification/challenge/" + session["trials"][1]["id"], token=node["exec_token"])
        self.assertEqual(self.request("POST", "/api/verification/claim", challenge2, node["exec_token"])[0], 409)

    def test_repeated_start_is_not_silent_reset_and_reminder_is_explicit(self):
        node, session = self.start_verification()
        self.assertEqual(self.request("POST", "/api/verification/start", {"account": node["account"],
                         "adapter": "v2", "budget": "manual", "scope_confirmed": True}, self.admin)[0], 409)
        self.request("POST", "/api/verification/control", {"session_id": session["id"], "action": "reminder"}, self.admin)
        task = self.task()
        self.assertEqual(self.claim(task, node["exec_token"])[0], 200)
