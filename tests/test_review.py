from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import patch
from tests.support import HTTPCase


class ReviewTests(HTTPCase):
    def publisher(self, account="publisher@example.invalid", reviewer="review@example.invalid"):
        status, data = self.request("POST", "/api/publishers",
                                    {"account": account, "reviewer": reviewer}, self.admin)
        self.assertEqual(status, 200, data)
        return data

    def publish(self, owner, policy="assisted", **extra):
        body = {"title": "审核任务", "review_policy": policy}
        if policy == "rules":
            body.update(rules={"kind": "json_sort", "records": [{"id": 2}, {"id": 1}],
                               "sort_key": "id", "direction": "asc"}, rules_authorized=True)
        else:
            body.update(details="把测试文字整理为摘要", criteria="每个结论须有对应证据")
        body.update(extra)
        status, data = self.request("POST", "/api/tasks", body, owner["publisher_token"])
        self.assertEqual(status, 200, data)
        return data

    def submitted(self, owner, policy="assisted", result="测试结果", worker_account="worker@example.invalid"):
        worker = self.node(worker_account)
        task = self.publish(owner, policy)
        self.assertEqual(self.claim(task, worker["exec_token"])[0], 200)
        self.assertEqual(self.finish(task, worker["exec_token"], result=result)[0], 200)
        return task, worker

    def claim_review(self, owner):
        status, poll = self.request("GET", owner["inbox_poll_url"])
        self.assertEqual(status, 200)
        self.assertTrue(poll["has_event"])
        status, data = self.request("POST", "/api/reviews/claim", {"event_id": poll["event_id"]}, owner["review_token"])
        self.assertEqual(status, 200, data)
        return data

    def test_publisher_scope_and_identity_are_server_derived(self):
        owner = self.publisher()
        other = self.publisher("other", "other-review")
        task = self.publish(owner, publisher_id=other["account"])
        self.assertEqual(self.request("GET", "/api/tasks", token=other["publisher_token"])[1]["total"], 0)
        self.assertEqual(self.request("GET", "/api/status", token=other["publisher_token"])[1]["summary"]["total"], 0)
        self.assertEqual(self.request("GET", "/api/tasks/" + task["id"], token=other["publisher_token"])[0], 404)
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": task["id"]}, other["publisher_token"])[0], 404)
        self.assertEqual(self.request("POST", "/api/nodes", {"account": "denied"}, owner["publisher_token"])[0], 401)
        self.assertEqual(self.request("GET", "/api/status", token=owner["review_token"])[0], 401)

    def test_result_and_job_commit_atomically_and_finish_is_idempotent(self):
        owner = self.publisher()
        worker = self.node()
        task = self.publish(owner)
        self.claim(task, worker["exec_token"])
        with patch.object(self.app.service.review, "enqueue", side_effect=__import__("sqlite3").OperationalError("test")):
            self.assertEqual(self.finish(task, worker["exec_token"])[0], 503)
        self.assertEqual(self.task_state(task)["status"], "running")
        for _ in range(3):
            self.assertEqual(self.finish(task, worker["exec_token"])[0], 200)
        with self.app.service.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM review_jobs").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM review_inbox").fetchone()[0], 1)

    def test_assistance_retry_ack_and_no_automatic_acceptance(self):
        owner = self.publisher()
        task, _ = self.submitted(owner)
        self.app.service.review.tick()
        item = self.claim_review(owner)
        again = self.claim_review(owner)
        self.assertEqual(item["receipt"], again["receipt"])
        payload = {**item, "recommendation": "pass", "evidence": "逐项核对后的证据", "reviewer_version": "test-only"}
        self.assertEqual(self.request("POST", "/api/reviews/ack", payload, owner["review_token"])[0], 409)
        for _ in range(2):
            self.assertEqual(self.request("POST", "/api/reviews/submit", payload, owner["review_token"])[0], 200)
        self.assertEqual(self.task_state(task)["status"], "pending_acceptance")
        self.assertEqual(self.request("POST", "/api/reviews/submit", {**payload, "evidence": "篡改"}, owner["review_token"])[0], 409)
        self.assertEqual(self.request("POST", "/api/reviews/ack", payload, owner["review_token"])[0], 200)
        self.assertFalse(self.request("GET", owner["inbox_poll_url"])[1]["has_event"])
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": task["id"]}, owner["review_token"])[0], 401)
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": task["id"]}, owner["publisher_token"])[0], 200)
        self.assertTrue(self.request("GET", owner["inbox_poll_url"])[1]["has_event"])

    def test_reviews_reject_cross_owner_self_review_and_stale_binding(self):
        owner = self.publisher(reviewer="worker@example.invalid")
        self.submitted(owner)
        self.app.service.review.tick()
        event = self.request("GET", owner["inbox_poll_url"])[1]["event_id"]
        notification = self.request("POST", "/api/reviews/claim", {"event_id": event}, owner["review_token"])[1]
        self.assertTrue(notification["notification_only"])
        self.assertNotIn("result", notification["task"])
        self.assertEqual(self.request("POST", "/api/reviews/submit", notification, owner["review_token"])[0], 403)
        self.assertEqual(self.request("POST", "/api/reviews/ack", notification, owner["review_token"])[0], 200)
        other = self.publisher("other", "different")
        self.assertEqual(self.request("POST", "/api/reviews/claim", {"event_id": event}, other["review_token"])[0], 404)
        task, _ = self.submitted(other, worker_account="worker2")
        self.app.service.review.tick()
        item = self.claim_review(other)
        item["binding"]["result_digest"] = "old"
        self.assertEqual(self.request("POST", "/api/reviews/submit", {**item, "recommendation": "pass",
                         "evidence": "proof", "reviewer_version": "v1"}, other["review_token"])[0], 409)
        with self.app.service.session(write=True) as c:
            c.execute("UPDATE task_contracts SET criteria_version=2 WHERE task_id=?", (task["id"],))
        self.assertEqual(self.request("POST", "/api/reviews/claim", item, other["review_token"])[0], 409)

    def test_rule_worker_concurrency_and_closed_browser(self):
        owner = self.publisher()
        task, worker = self.submitted(owner, "rules", '[{"id":1},{"id":2}]')
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.app.service.review.tick(), range(4)))
        self.assertEqual(self.task_state(task)["status"], "accepted")
        self.assertEqual(self.finish(task, worker["exec_token"], result='[{"id":1},{"id":2}]')[0], 200)
        with self.app.service.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM events WHERE kind='task_accepted'").fetchone()[0], 1)

    def test_format_only_or_fabricated_output_never_passes(self):
        owner = self.publisher()
        task, _ = self.submitted(owner, "rules", '[{"id":1},{"id":3}]')
        self.app.service.review.tick()
        self.assertEqual(self.task_state(task)["status"], "pending_acceptance")
        detail = self.request("GET", "/api/tasks/" + task["id"], token=owner["publisher_token"])[1]
        self.assertEqual(detail["review"]["job"]["state"], "needs_revision")

    def test_rule_contract_rejects_extra_requirements_and_invalid_shapes(self):
        from app.review import check_result
        owner = self.publisher()
        body = {"title": "test", "review_policy": "rules", "rules_authorized": True,
                "rules": {"kind": "json_sort", "records": [{"id": 1}], "sort_key": "id", "direction": "asc"}}
        for extra in ({"details": "额外语义要求"}, {"criteria": "所有结论属实"}, {"rules_authorized": False},
                      {"rules": {"kind": "markdown_headers"}}):
            self.assertEqual(self.request("POST", "/api/tasks", {**body, **extra}, owner["publisher_token"])[0], 400)
        self.assertFalse(check_result("rules", body["rules"], '[{"id":0,"id":1}]')["passed"])

    def test_revocation_and_worker_fault_do_not_fail_task(self):
        owner = self.publisher()
        task, _ = self.submitted(owner, "rules", '[{"id":1},{"id":2}]')
        self.request("POST", "/api/publishers/toggle", {"account": owner["account"], "enabled": False}, self.admin)
        self.assertEqual(self.request("GET", owner["inbox_poll_url"])[0], 404)
        self.app.service.review.tick()
        self.assertEqual(self.task_state(task)["status"], "pending_acceptance")

    def test_manual_revision_is_audited_and_never_requeues(self):
        owner = self.publisher()
        task, _ = self.submitted(owner, "manual")
        self.app.service.review.tick()
        body = {"id": task["id"], "note": "缺少第二条记录"}
        for _ in range(2):
            self.assertEqual(self.request("POST", "/api/tasks/revise", body, owner["publisher_token"])[0], 200)
        self.assertEqual(self.task_state(task)["status"], "pending_acceptance")
        with self.app.service.session() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM events WHERE kind='revision_requested'").fetchone()[0], 1)

    def test_publisher_cannot_manually_accept_own_execution(self):
        owner = self.publisher(account="worker@example.invalid")
        task, _ = self.submitted(owner)
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": task["id"]}, owner["publisher_token"])[0], 403)

    def test_historical_task_remains_manual_without_inferred_ownership(self):
        with self.app.service.session(write=True) as c:
            c.execute("INSERT INTO tasks VALUES('historical','title','input',NULL,'pending_acceptance','old','result',1,1)")
        self.app.service.review.tick()
        self.assertEqual(self.request("GET", "/api/tasks/historical", token=self.admin)[1]["review"]["policy"], "legacy_manual")
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": "historical"}, self.admin)[0], 200)

    def test_worker_crash_rolls_back_and_safe_recalculation_survives(self):
        owner = self.publisher()
        task, _ = self.submitted(owner, "rules", '[{"id":1},{"id":2}]')
        with patch.object(self.app.service, "event", side_effect=__import__("sqlite3").OperationalError("simulated")):
            with self.assertRaises(__import__("sqlite3").OperationalError):
                self.app.service.review.tick()
        self.assertEqual(self.task_state(task)["status"], "pending_acceptance")
        self.app.service.review.tick()
        self.assertEqual(self.task_state(task)["status"], "accepted")

    def test_rotation_requires_confirmation_and_preserves_jobs(self):
        owner = self.publisher()
        task, _ = self.submitted(owner)
        body = {"account": owner["account"], "reviewer": owner["reviewer"], "version": 1}
        self.assertEqual(self.request("POST", "/api/publishers/rotate", body, self.admin)[0], 409)
        status, fresh = self.request("POST", "/api/publishers/rotate", {**body, "confirm": True}, self.admin)
        self.assertEqual(status, 200)
        self.assertEqual(fresh["version"], 2)
        self.assertEqual(self.request("GET", "/api/status", token=owner["publisher_token"])[0], 401)
        self.assertEqual(self.request("GET", owner["inbox_poll_url"])[0], 404)
        self.assertEqual(self.request("GET", "/api/tasks/" + task["id"], token=fresh["publisher_token"])[0], 200)

    def test_manual_accept_keeps_prior_revision_evidence(self):
        owner = self.publisher()
        task, _ = self.submitted(owner, "manual")
        self.app.service.review.tick()
        self.request("POST", "/api/tasks/revise", {"id": task["id"], "note": "先核对来源"}, owner["publisher_token"])
        self.request("POST", "/api/tasks/accept", {"id": task["id"]}, owner["publisher_token"])
        decisions = self.request("GET", "/api/tasks/" + task["id"], token=owner["publisher_token"])[1]["review"]["decisions"]
        self.assertEqual(len(decisions), 2)
        self.assertIn("先核对来源", decisions[0]["decision"])
