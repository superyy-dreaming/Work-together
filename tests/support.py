import http.client
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from scripts.common import load_app


class HTTPCase(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="muse-test-")
        self.addCleanup(self.temporary.cleanup)
        self.admin = secrets.token_urlsafe(32)
        self.handle = secrets.token_urlsafe(32)
        self.app = load_app(Path(self.temporary.name) / "test.db", self.admin, self.handle)
        self.app.db().close()
        # 原实现连接没有显式关闭；测试集中收集并在请求线程内关闭，避免跨线程关闭。
        # 不改变 SQL、事务和返回值。并发测试仍经过原 handler 和真实 SQLite。
        original_db = self.app.db
        connections = threading.local()

        def tracked_db():
            connection = original_db()
            connections.items.append(connection)
            return connection

        self.app.db = tracked_db
        parent = self.app.H

        class Handler(parent):
            def handle(self):
                connections.items = []
                try:
                    super().handle()
                finally:
                    for connection in connections.items:
                        connection.close()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def request(self, method, path, body=None, token=None):
        headers = {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body)
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            connection.request(method, path, data, headers)
            response = connection.getresponse()
            raw = response.read()
            result = (json.loads(raw) if response.getheader("Content-Type", "").startswith(
                "application/json") else raw.decode())
            return response.status, result
        finally:
            connection.close()

    def node(self, account="worker@example.invalid"):
        status, result = self.request("POST", "/api/nodes", {"account": account}, self.admin)
        self.assertEqual(status, 200)
        return result

    def task(self, assignee=None):
        status, result = self.request("POST", "/api/tasks", {
            "title": "合成测试任务", "details": "请整理：一、记录；二、摘要。",
            "assignee": assignee,
        }, self.admin)
        self.assertEqual(status, 200)
        return result

    def task_state(self, task):
        status, result = self.request("GET", "/api/status", token=self.admin)
        self.assertEqual(status, 200)
        return next(row for row in result["tasks"] if row["id"] == task["id"])

    def claim(self, task, token):
        return self.request("POST", "/api/tasks/claim",
                            {"dispatch_id": task["dispatch_id"]}, token)

    def finish(self, task, token, **extra):
        return self.request("POST", "/api/tasks/finish",
                            {"dispatch_id": task["dispatch_id"], "result": "测试产物", **extra},
                            token)
