"""执行身份、持久化恢复、并发与新增读接口的集成测试。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
from pathlib import Path
import sqlite3
import threading
import time
from unittest.mock import patch

from scripts.common import load_app
from tests.support import HTTPCase
from app.presence import credential_key


class ReliabilityTests(HTTPCase):
    def test_wrong_executor_cannot_finish(self):
        owner, other = self.node("owner@example.invalid"), self.node("other@example.invalid")
        task = self.task()
        self.claim(task, owner["exec_token"])
        self.assertEqual(self.finish(task, other["exec_token"])[0], 403)
        self.assertEqual(self.task_state(task)["status"], "running")

    def test_other_executor_cannot_recover_claim(self):
        owner, other = self.node("owner@example.invalid"), self.node("other@example.invalid")
        task = self.task()
        self.claim(task, owner["exec_token"])
        status, result = self.claim(task, other["exec_token"])
        self.assertEqual(status, 409)
        self.assertNotIn("details", result)

    def test_claim_survives_new_application_instance(self):
        worker = self.node()
        task = self.task()
        original = self.claim(task, worker["exec_token"])[1]
        restarted = load_app(Path(self.app.DB), self.admin, self.handle)
        recovered = restarted.service.claim(worker["exec_token"], {"dispatch_id": task["dispatch_id"]})
        self.assertTrue(recovered["already_claimed"])
        self.assertEqual(recovered["attempt_id"], original["attempt_id"])
        self.assertEqual(recovered["details"], original["details"])
        self.assertEqual(restarted.service.finish(worker["exec_token"],
                         {"dispatch_id": task["dispatch_id"], "result": "done"}), {"ok": True})

    def test_pause_allows_existing_execution_finish_and_recovery(self):
        worker, task = self.node(), self.task()
        first = self.claim(task, worker["exec_token"])[1]
        self.request("POST", "/api/nodes/toggle", {"account": worker["account"], "accept_on": 0}, self.admin)
        repeat = self.claim(task, worker["exec_token"])[1]
        self.assertEqual(first["attempt_id"], repeat["attempt_id"])
        self.assertTrue(repeat["already_claimed"])
        self.assertEqual(self.finish(task, worker["exec_token"]), (200, {"ok": True}))

    def test_single_slot_blocks_second_task_and_poll(self):
        worker = self.node()
        first, second = self.task(), self.task()
        self.claim(first, worker["exec_token"])
        self.assertEqual(self.claim(second, worker["exec_token"])[0], 409)
        self.assertFalse(self.request("GET", "/poll/" + worker["poll_handle"])[1]["has_task"])
        self.finish(first, worker["exec_token"])
        self.assertEqual(self.claim(second, worker["exec_token"])[0], 200)

    def test_concurrent_different_nodes_one_task(self):
        workers = [self.node(f"node-{index}@example.invalid") for index in range(8)]
        task, barrier = self.task(), threading.Barrier(8)
        def run(worker):
            barrier.wait()
            return self.claim(task, worker["exec_token"])
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(run, workers))
        self.assertEqual(sum(status == 200 for status, _ in results), 1)
        self.assertEqual(sum(status == 409 for status, _ in results), 7)

    def test_concurrent_same_node_two_tasks(self):
        worker = self.node()
        tasks, barrier = [self.task(), self.task()], threading.Barrier(2)
        def run(task):
            barrier.wait()
            return self.claim(task, worker["exec_token"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, tasks))
        self.assertEqual(sorted(status for status, _ in results), [200, 409])

    def test_finish_replay_after_accept_preserves_all_task_data(self):
        worker, task = self.node(), self.task()
        self.claim(task, worker["exec_token"])
        self.finish(task, worker["exec_token"])
        self.request("POST", "/api/tasks/accept", {"id": task["id"]}, self.admin)
        before = self.task_state(task)
        self.assertEqual(self.finish(task, worker["exec_token"]), (200, {"ok": True}))
        self.assertEqual(self.task_state(task), before)

    def test_different_finish_result_is_rejected(self):
        worker, task = self.node(), self.task()
        self.claim(task, worker["exec_token"])
        self.finish(task, worker["exec_token"])
        self.assertEqual(self.finish(task, worker["exec_token"], result="overwrite")[0], 409)
        self.assertEqual(self.task_state(task)["result"], "测试产物")

    def test_wrong_attempt_and_epoch_are_rejected(self):
        worker, task = self.node(), self.task()
        self.claim(task, worker["exec_token"])
        for field in ({"attempt_id": "old"}, {"epoch": 0}):
            with self.subTest(field=field):
                self.assertEqual(self.finish(task, worker["exec_token"], **field)[0], 409)
        self.assertEqual(self.task_state(task)["status"], "running")

    def test_unclaimed_task_cannot_finish_or_accept(self):
        worker, task = self.node(), self.task()
        self.assertEqual(self.finish(task, worker["exec_token"])[0], 409)
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": task["id"]}, self.admin)[0], 409)
        self.assertEqual(self.task_state(task)["status"], "queued")

    def test_rotation_requires_confirmation_version_and_no_active_execution(self):
        worker = self.node()
        body = {"account": worker["account"], "credential_version": 1, "confirm": True}
        self.assertEqual(self.request("POST", "/api/nodes/rotate", {**body, "confirm": False}, self.admin)[0], 400)
        self.assertEqual(self.request("POST", "/api/nodes/rotate", {**body, "credential_version": 0}, self.admin)[0], 409)
        task = self.task()
        self.claim(task, worker["exec_token"])
        self.assertEqual(self.request("POST", "/api/nodes/rotate", body, self.admin)[0], 409)
        self.finish(task, worker["exec_token"])
        status, fresh = self.request("POST", "/api/nodes/rotate", body, self.admin)
        self.assertEqual(status, 200)
        self.assertEqual(fresh["credential_version"], 2)
        self.assertEqual(self.request("GET", "/poll/" + worker["poll_handle"])[0], 404)
        self.assertEqual(self.claim(self.task(), worker["exec_token"])[0], 401)
        self.assertEqual(self.claim(self.task(), fresh["exec_token"])[0], 200)

    def test_credential_reads_are_non_mutating_and_no_fixed_origin(self):
        worker = self.node()
        for _ in range(2):
            current = self.request("GET", "/api/nodes/worker%40example.invalid", token=self.admin)[1]
            self.assertEqual(current["exec_token"], worker["exec_token"])
            self.assertEqual(current["credential_version"], 1)
            self.assertTrue(current["poll_url"].startswith("/poll/"))
            self.assertEqual(current["install_instruction"], current["step1"] + "\n\n" + current["step2"])
            self.assertNotIn("ifif.1mindtech.com", str(current))

    def test_usage_identity_range_and_source(self):
        worker = self.node()
        self.assertEqual(self.request("POST", "/api/usage",
                         {"account": "other", "pct": 50}, worker["exec_token"])[0], 403)
        for value in (-1, 101, True, "50", None):
            with self.subTest(value=value):
                self.assertEqual(self.request("POST", "/api/usage",
                                 {"pct": value}, worker["exec_token"])[0], 400)
        self.assertEqual(self.request("POST", "/api/usage", {"pct": 0}, worker["exec_token"])[0], 200)
        item = self.request("GET", "/api/status", token=self.admin)[1]["usage"][0]
        self.assertEqual((item["pct"], item["account"], item["source"]), (0, worker["account"], "node"))

    def test_full_statistics_pagination_and_literal_search(self):
        with closing(sqlite3.connect(self.app.DB)) as connection:
            connection.executemany("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?)",
                [(f"task-{i}", "literal % value" if i == 50 else f"Task {i}", "text", None,
                  "queued", f"dispatch-{i}", None, time.time() + i, time.time()) for i in range(55)])
            connection.commit()
        status = self.request("GET", "/api/status", token=self.admin)[1]
        self.assertEqual(len(status["tasks"]), 50)
        self.assertEqual(status["summary"]["queued"], 55)
        self.assertEqual(status["summary"]["total"], 55)
        first = self.request("GET", "/api/tasks?limit=12&page=1", token=self.admin)[1]
        second = self.request("GET", "/api/tasks?limit=12&page=2", token=self.admin)[1]
        self.assertEqual(first["total"], 55)
        self.assertFalse({t["id"] for t in first["tasks"]} & {t["id"] for t in second["tasks"]})
        self.assertEqual(self.request("GET", "/api/tasks?q=%25", token=self.admin)[1]["total"], 1)
        self.assertEqual(self.request("GET", "/api/tasks?limit=999", token=self.admin)[0], 400)

    def test_detail_records_are_real_and_do_not_expose_credentials(self):
        worker, task = self.node(), self.task()
        self.claim(task, worker["exec_token"])
        self.finish(task, worker["exec_token"])
        data = self.request("GET", "/api/tasks/" + task["id"], token=self.admin)[1]
        self.assertEqual([e["kind"] for e in data["events"]], ["task_created", "task_claimed", "task_submitted"])
        self.assertEqual(data["task"]["executor"], worker["account"])
        self.assertEqual(len(data["executions"]), 1)
        self.assertNotIn(worker["exec_token"], str(data))

    def test_legacy_identity_is_explicit_and_unmapped_usage_is_rejected(self):
        task = self.task()
        claimed = self.claim(task, self.admin)[1]
        self.assertEqual(claimed["executor"], "__legacy_global__")
        self.assertEqual(self.finish(task, self.admin)[0], 200)
        self.assertEqual(self.request("POST", "/api/usage", {"pct": 20}, self.admin)[0], 409)

    def test_explicit_legacy_mapping_respects_node_pause(self):
        worker = self.node()
        mapped = load_app(Path(self.app.DB), self.admin, self.handle, legacy_account=worker["account"])
        self.request("POST", "/api/nodes/toggle", {"account": worker["account"], "accept_on": 0}, self.admin)
        self.task(worker["account"])
        self.assertFalse(mapped.service.poll(self.handle)["has_task"])

    def test_old_database_upgrade_keeps_rows_without_guessing_execution(self):
        legacy_path = Path(self.temporary.name) / "legacy.db"
        with closing(sqlite3.connect(legacy_path)) as connection:
            connection.execute("""CREATE TABLE tasks(id TEXT PRIMARY KEY,title TEXT,details TEXT,
                assignee TEXT,status TEXT,dispatch_id TEXT,result TEXT,created REAL,updated REAL)""")
            connection.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?)",
                ("old", "旧执行", "text", None, "running", "old-dispatch", None, 1, 1))
            connection.commit()
        upgraded = load_app(legacy_path, self.admin, self.handle)
        data = upgraded.service.status(self.admin)
        self.assertEqual(data["summary"]["needs_review"], 1)
        self.assertEqual(data["tasks"][0]["updated"], 1)
        self.assertIsNone(data["tasks"][0]["executor"])
        with closing(sqlite3.connect(legacy_path)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM executions").fetchone()[0], 0)

    def test_invalid_json_and_request_types(self):
        for body in ("{broken", "[]", '{"pct":NaN}'):
            client = http.client.HTTPConnection(*self.server.server_address, timeout=5)
            try:
                client.request("POST", "/api/tasks", body,
                               {"Authorization": "Bearer " + self.admin, "Content-Type": "application/json"})
                response = client.getresponse()
                response.read()
                self.assertEqual(response.status, 400)
            finally:
                client.close()
        for body in ({"title": ["bad"], "details": "text"}, {"title": "name", "details": "HTTPS://bad.test"}):
            self.assertEqual(self.request("POST", "/api/tasks", body, self.admin)[0], 400)

    def test_static_assets_and_no_traversal(self):
        for path in ("/static/styles.css", "/static/app.js", "/static/icons/home.svg"):
            self.assertEqual(self.request("GET", path)[0], 200)
        for path in ("/static/../service.py", "/static/%2e%2e/server.py",
                     "/static/.env", "/static/icons/._home.svg"):
            self.assertEqual(self.request("GET", path)[0], 404)


class ContactTests(HTTPCase):
    def node_status(self):
        status, result = self.request("GET", "/api/status", token=self.admin)
        self.assertEqual(status, 200)
        return result["nodes"][0]

    def test_configuration_and_admin_reads_do_not_establish_contact(self):
        worker = self.node()
        self.request("GET", "/api/nodes/worker%40example.invalid", token=self.admin)
        self.assertEqual(self.node_status()["contact"]["state"], "never")
        self.assertEqual(self.request("GET", "/poll/invalid")[0], 404)
        data = self.node_status()
        self.assertEqual(data["contact"]["poll_count"], 0)
        self.assertNotIn(worker["poll_handle"], str(data))
        self.assertNotIn(worker["exec_token"], str(data))
        self.assertNotIn(credential_key(worker["poll_handle"]), str(data))

    def test_valid_poll_is_recorded_when_empty_paused_or_busy(self):
        worker = self.node()
        path = "/poll/" + worker["poll_handle"]
        self.assertEqual(self.request("GET", path), (200, {"has_task": False, "poll_interval": 30}))
        task = self.task()
        self.claim(task, worker["exec_token"])
        self.assertFalse(self.request("GET", path)[1]["has_task"])
        self.request("POST", "/api/nodes/toggle", {"account": worker["account"], "accept_on": 0}, self.admin)
        self.assertFalse(self.request("GET", path)[1]["has_task"])
        data = self.node_status()
        self.assertEqual(data["contact"]["poll_count"], 3)
        self.assertEqual(data["contact"]["state"], "recent")
        self.assertEqual(data["accept_on"], 0)
        self.assertEqual(data["running_count"], 1)

    def test_observation_error_does_not_break_poll_and_recovers(self):
        worker, task = self.node(), self.task()
        with patch.object(self.app.service.presence, "connection", side_effect=sqlite3.OperationalError("locked")):
            with self.assertLogs("app.presence", level="WARNING") as logs:
                status, result = self.request("GET", "/poll/" + worker["poll_handle"])
            self.assertNotIn(worker["poll_handle"], str(logs.output))
            self.assertEqual(status, 200)
            self.assertEqual(result["dispatch_id"], task["dispatch_id"])
        self.assertEqual(self.node_status()["contact"]["state"], "unavailable")
        self.request("GET", "/poll/" + worker["poll_handle"])
        self.assertEqual(self.node_status()["contact"]["state"], "recent")
        self.assertEqual(self.task_state(task)["status"], "queued")

    def test_observation_does_not_wait_for_business_write_lock(self):
        worker = self.node()
        with self.app.service.session(write=True):
            with self.assertLogs("app.presence", level="WARNING"):
                self.assertEqual(self.request("GET", "/poll/" + worker["poll_handle"])[0], 200)
        self.assertEqual(self.node_status()["contact"]["state"], "unavailable")

    def test_rotation_and_late_old_observation_do_not_verify_new_credentials(self):
        worker = self.node()
        self.request("GET", "/poll/" + worker["poll_handle"])
        status, fresh = self.request("POST", "/api/nodes/rotate",
            {"account": worker["account"], "credential_version": 1, "confirm": True}, self.admin)
        self.assertEqual(status, 200)
        self.app.service.presence.record("node", worker["account"], credential_key(worker["poll_handle"]), time.time())
        self.assertEqual(self.node_status()["contact"]["state"], "never")
        self.assertEqual(self.request("GET", "/poll/" + worker["poll_handle"])[0], 404)
        self.request("GET", "/poll/" + fresh["poll_handle"])
        self.assertEqual(self.node_status()["contact"]["poll_count"], 1)

    def test_expired_observation_never_releases_execution_or_changes_switch(self):
        worker, task = self.node(), self.task()
        self.claim(task, worker["exec_token"])
        self.app.service.presence.record("node", worker["account"], credential_key(worker["poll_handle"]), time.time() - 181)
        data = self.node_status()
        self.assertEqual(data["contact"]["state"], "stale")
        self.assertEqual((data["running_count"], data["accept_on"]), (1, 1))
        self.assertEqual(self.task_state(task)["status"], "running")

    def test_real_execution_evidence_links_same_result_and_acceptance(self):
        worker, task = self.node(), self.task()
        self.assertIsNone(self.node_status()["execution_evidence"]["last_claim"])
        self.claim(task, worker["exec_token"])
        self.assertEqual(self.node_status()["execution_evidence"]["last_claim"]["task_id"], task["id"])
        self.assertIsNone(self.node_status()["execution_evidence"]["last_completed"])
        self.finish(task, worker["exec_token"])
        self.assertIsNone(self.node_status()["execution_evidence"]["last_completed"]["accepted_at"])
        self.request("POST", "/api/tasks/accept", {"id": task["id"]}, self.admin)
        completed = self.node_status()["execution_evidence"]["last_completed"]
        self.assertEqual(completed["task_id"], task["id"])
        self.assertLessEqual(completed["claimed"], completed["finished"])
        self.assertLessEqual(completed["finished"], completed["accepted_at"])
        self.assertEqual(self.node_status()["contact"]["state"], "never")

    def test_legacy_poll_is_separate_even_when_explicitly_mapped(self):
        worker = self.node()
        mapped = load_app(Path(self.app.DB), self.admin, self.handle, legacy_account=worker["account"])
        mapped.service.poll(self.handle)
        result = mapped.service.status(self.admin)
        self.assertEqual(result["nodes"][0]["contact"]["state"], "never")
        self.assertEqual(result["legacy_connection"]["contact"]["state"], "recent")
        self.assertEqual(result["legacy_connection"]["account"], worker["account"])

    def test_observation_survives_restart_and_concurrent_polls(self):
        worker = self.node()
        with ThreadPoolExecutor(max_workers=3) as pool:
            # 同进程观测串行化，避免与自身写入竞争。
            results = list(pool.map(lambda _: self.request("GET", "/poll/" + worker["poll_handle"]), range(3)))
        self.assertTrue(all(status == 200 for status, _ in results))
        restarted = load_app(Path(self.app.DB), self.admin, self.handle)
        data = restarted.service.status(self.admin)["nodes"][0]["contact"]
        self.assertEqual(data["poll_count"], 3)
        self.assertEqual(data["state"], "recent")
