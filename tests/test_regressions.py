"""断言正确行为，当前源码应真实失败；禁止 expectedFailure 或反向断言。"""
from concurrent.futures import ThreadPoolExecutor
import threading

from tests.support import HTTPCase


class RegressionTests(HTTPCase):
    def test_R01_paused_node_cannot_claim(self):
        worker = self.node()
        task = self.task(worker["account"])
        self.request("POST", "/api/nodes/toggle",
                     {"account": worker["account"], "accept_on": 0}, self.admin)
        status, result = self.claim(task, worker["exec_token"])
        self.assertEqual(self.task_state(task)["status"], "queued",
                         f"暂停节点领取后状态被改变：HTTP {status}, {result}")
        self.assertIn(status, (403, 409))

    def test_R02_other_account_cannot_claim_assigned_task(self):
        worker = self.node("node-b@example.invalid")
        self.node("node-a@example.invalid")
        task = self.task("node-a@example.invalid")
        status, _ = self.claim(task, worker["exec_token"])
        self.assertEqual(self.task_state(task)["status"], "queued", "跨账号领取成功")
        self.assertIn(status, (403, 409))

    def test_R03_executor_cannot_bypass_acceptance(self):
        worker = self.node()
        task = self.task()
        self.claim(task, worker["exec_token"])
        self.finish(task, worker["exec_token"], status="accepted")
        self.assertIn(self.task_state(task)["status"], ("running", "pending_acceptance"),
                      "执行端绕过了管理员验收")

    def test_R04_duplicate_finish_is_successful_and_immutable(self):
        worker = self.node()
        task = self.task()
        self.claim(task, worker["exec_token"])
        self.assertEqual(self.finish(task, worker["exec_token"]), (200, {"ok": True}))
        before = self.task_state(task)
        status, result = self.finish(task, worker["exec_token"])
        self.assertEqual(status, 200)
        self.assertTrue(result.get("ok"), "响应丢失后重试无法确认已完成")
        self.assertEqual(self.task_state(task), before)

    def test_R05_concurrent_claim_has_one_winner(self):
        worker = self.node()
        task = self.task()
        barrier = threading.Barrier(2, timeout=4)
        original_db = self.app.db

        class Cursor:
            def __init__(self, inner, transaction_started):
                self.inner = inner
                self.transaction_started = transaction_started

            def fetchone(self):
                row = self.inner.fetchone()
                # 只控制调度：让两个真实请求都完成 SELECT，再允许各自 UPDATE。
                if (not self.transaction_started and row is not None
                        and row["status"] == "queued"):
                    barrier.wait()
                return row

        class Connection:
            def __init__(self, inner):
                self.inner = inner

            def execute(self, sql, parameters=()):
                cursor = self.inner.execute(sql, parameters)
                if sql.startswith("SELECT * FROM tasks WHERE dispatch_id="):
                    return Cursor(cursor, self.inner.in_transaction)
                return cursor

            def __getattr__(self, name):
                return getattr(self.inner, name)

        self.app.db = lambda: Connection(original_db())
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.claim, task, worker["exec_token"]) for _ in range(2)]
            results = [future.result() for future in futures]
        winners = sum(status == 200 and body.get("already_claimed") is False
                      for status, body in results)
        self.assertEqual(winners, 1, f"同一派发出现多个执行获准响应：{results}")

    def test_R06_recreating_node_does_not_rotate_credentials(self):
        worker = self.node()
        status, _ = self.request("POST", "/api/nodes",
                                {"account": worker["account"]}, self.admin)
        self.assertIn(status, (200, 409))
        current = self.request("GET", "/api/nodes/worker%40example.invalid",
                               token=self.admin)[1]
        self.assertTrue(current["poll_handle"] == worker["poll_handle"]
                        and current["exec_token"] == worker["exec_token"],
                        "重复创建静默更换了句柄或 token")
