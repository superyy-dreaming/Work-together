from tests.support import HTTPCase


class BaselineTests(HTTPCase):
    def test_admin_routes_require_admin(self):
        worker = self.node()
        requests = [
            ("GET", "/api/status", None),
            ("GET", "/api/nodes/worker%40example.invalid", None),
            ("POST", "/api/tasks", {"title": "测试"}),
            ("POST", "/api/nodes", {"account": "other@example.invalid"}),
            ("POST", "/api/nodes/toggle", {"account": worker["account"], "accept_on": 0}),
            ("POST", "/api/tasks/accept", {"id": "unknown"}),
        ]
        for token in (None, "invalid", worker["exec_token"]):
            for method, path, body in requests:
                with self.subTest(token_kind="missing" if token is None else "non-admin",
                                  path=path):
                    self.assertEqual(self.request(method, path, body, token)[0], 401)

    def test_executor_routes_reject_unknown_credentials(self):
        for path in ("/api/tasks/claim", "/api/tasks/finish", "/api/usage"):
            with self.subTest(path=path):
                self.assertEqual(self.request("POST", path, {}, "invalid")[0], 401)

    def test_complete_lifecycle(self):
        worker = self.node()
        task = self.task(worker["account"])
        status, signal = self.request("GET", "/poll/" + worker["poll_handle"])
        self.assertEqual(status, 200)
        self.assertTrue(signal["has_task"])
        self.assertEqual(signal["dispatch_id"], task["dispatch_id"])
        status, claimed = self.claim(task, worker["exec_token"])
        self.assertEqual(status, 200)
        self.assertFalse(claimed["already_claimed"])
        self.assertIn("details", claimed)
        self.assertEqual(self.task_state(task)["status"], "running")
        self.assertFalse(self.request("GET", "/poll/" + worker["poll_handle"])[1]["has_task"])
        self.assertEqual(self.finish(task, worker["exec_token"]), (200, {"ok": True}))
        self.assertEqual(self.task_state(task)["status"], "pending_acceptance")
        self.assertEqual(self.request("POST", "/api/tasks/accept",
                                      {"id": task["id"]}, self.admin), (200, {"ok": True}))
        self.assertEqual(self.task_state(task)["status"], "accepted")

    def test_pause_blocks_poll_then_resume(self):
        worker = self.node()
        self.task(worker["account"])
        for enabled in (0, 1):
            self.request("POST", "/api/nodes/toggle",
                         {"account": worker["account"], "accept_on": enabled}, self.admin)
            status, result = self.request("GET", "/poll/" + worker["poll_handle"])
            self.assertEqual(status, 200)
            self.assertEqual(result["has_task"], bool(enabled))

    def test_poll_assignment_and_legacy_pool(self):
        worker = self.node()
        self.task("someone-else@example.invalid")
        for handle in (worker["poll_handle"], self.handle):
            self.assertFalse(self.request("GET", "/poll/" + handle)[1]["has_task"])
        task = self.task()
        for handle in (worker["poll_handle"], self.handle):
            self.assertEqual(self.request("GET", "/poll/" + handle)[1]["dispatch_id"],
                             task["dispatch_id"])
        self.assertEqual(self.request("GET", "/poll/invalid")[0], 404)

    def test_sequential_claim_does_not_report_new_execution(self):
        worker = self.node()
        task = self.task()
        self.claim(task, worker["exec_token"])
        status, result = self.claim(task, worker["exec_token"])
        self.assertEqual(status, 200)
        self.assertTrue(result["already_claimed"])
        self.assertEqual(result["id"], task["id"])

    def test_usage_and_credential_view(self):
        worker = self.node()
        body = {"account": worker["account"], "pct": 25.0, "reset_at": "fixture-time"}
        self.assertEqual(self.request("POST", "/api/usage", body, worker["exec_token"]),
                         (200, {"ok": True}))
        usage = self.request("GET", "/api/status", token=self.admin)[1]["usage"]
        self.assertEqual(usage[0]["pct"], 25.0)
        status, credentials = self.request("GET", "/api/nodes/worker%40example.invalid",
                                           token=self.admin)
        self.assertEqual(status, 200)
        self.assertEqual(credentials["exec_token"], worker["exec_token"])

    def test_public_page_definition_and_lowercase_link_rejection(self):
        self.assertIn("算力共享平台", self.request("GET", "/")[1])
        self.assertIn("task_types", self.request("GET", "/api/task-definition")[1])
        self.assertEqual(self.request("GET", "/missing")[0], 404)
        self.assertEqual(self.request("POST", "/api/tasks", {
            "title": "测试", "details": "https://example.invalid",
        }, self.admin)[0], 400)
