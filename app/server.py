#!/usr/bin/env python3
"""Muse Together HTTP 入口；业务事务与静态界面独立维护。"""
import json
import mimetypes
import os
from pathlib import Path
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import storage
from app.service import ApiError, Service

DB = os.environ.get("MVP_DB", str(Path(__file__).with_name("mvp.db")))
EXEC_TOKEN = os.environ.get("EXEC_TOKEN", "")
POLL_HANDLE = os.environ.get("POLL_HANDLE", "")
LEGACY_ACCOUNT = os.environ.get("LEGACY_ACCOUNT", "")
PORT = int(os.environ.get("PORT", "18080"))
STATIC = Path(__file__).with_name("static")
STATIC_SUFFIXES = {".html", ".css", ".js", ".svg", ".png", ".webp", ".ico", ".woff2"}
_schema_lock = threading.Lock()
_schema_ready = False


def db():
    global _schema_ready
    connection = sqlite3.connect(DB, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    if not _schema_ready:
        with _schema_lock:
            if not _schema_ready:
                try:
                    storage.initialize(connection)
                except Exception:
                    connection.close()
                    raise
                _schema_ready = True
    return connection


service = Service(lambda: db(), EXEC_TOKEN, POLL_HANDLE, LEGACY_ACCOUNT)


class H(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # 句柄在路径中，不能把默认 HTTP access log 当成普通日志输出。
        pass

    def respond(self, body, code=200, content_type="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; "
                         "style-src 'self'; img-src 'self' blob:; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, obj, code=200):
        self.respond(json.dumps(obj, ensure_ascii=False, allow_nan=False).encode(), code)

    def token(self):
        header = self.headers.get("Authorization", "")
        return header[7:] if header.startswith("Bearer ") else ""

    def body(self, maximum=512 * 1024):
        if self.headers.get("Transfer-Encoding"):
            raise ApiError(400, "invalid_body", "不支持 Transfer-Encoding")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ApiError(400, "invalid_body", "Content-Length 无效") from error
        if length < 0 or length > maximum:
            raise ApiError(413, "body_too_large", f"请求体不得超过 {maximum // 1024} KiB")
        if length and self.headers.get_content_type() != "application/json":
            raise ApiError(415, "content_type", "请使用 application/json")
        try:
            data = json.loads(self.rfile.read(length) or b"{}",
                              parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        except (ValueError, UnicodeError) as error:
            raise ApiError(400, "invalid_json", "JSON 格式无效") from error
        if not isinstance(data, dict):
            raise ApiError(400, "invalid_json", "请求体必须是 JSON 对象")
        return data

    def guarded(self, action):
        try:
            action()
        except ApiError as error:
            self.send_json({"error": str(error), "code": error.code}, error.status)
        except sqlite3.OperationalError:
            self.send_json({"error": "数据库暂不可用，请稍后查询操作结果", "code": "database_unavailable"}, 503)
        except sqlite3.IntegrityError:
            self.send_json({"error": "数据状态已变化，请刷新后核对", "code": "state_conflict"}, 409)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self.guarded(self.get)

    def get(self):
        parsed = urlsplit(self.path)
        path, token = parsed.path, self.token()
        if path == "/" or path.startswith("/static/"):
            relative = "index.html" if path == "/" else unquote(path[8:])
            target = STATIC / relative
            if (not relative or target.is_symlink() or not target.is_file()
                    or STATIC.resolve() not in target.resolve().parents
                    or any(part.startswith(".") for part in Path(relative).parts)
                    or (target.suffix not in STATIC_SUFFIXES and target.name != "LICENSE.txt" and relative != "muse-onboarding.md")):
                raise ApiError(404, "not_found", "not found")
            mime = "text/plain" if relative == "muse-onboarding.md" else mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self.respond(target.read_bytes(), content_type=mime + "; charset=utf-8")
        elif path.startswith("/poll/"):
            self.send_json(service.poll(unquote(path[6:]), parse_qs(parsed.query).get("image_protocol") == ["1"]))
        elif path.startswith("/review-poll/"):
            self.send_json(service.review.poll(unquote(path[13:])))
        elif path == "/api/reviews/inbox":
            self.send_json(service.review.inbox(token))
        elif path == "/api/verification/poll":
            self.send_json(service.autonomy.poll(token))
        elif path.startswith("/api/verification/challenge/"):
            self.send_json(service.autonomy.challenge(token, unquote(path[28:])))
        elif path == "/api/task-definition":
            self.send_json({"task_types": ["整理", "摘要", "改写", "生图"],
                            "fields": ["title", "details", "assignee"],
                            "image_protocol": 1,
                            "constraints": "文本任务限S级自包含纯文本。生图仅文字提示、指定账号及单次授权，人工验收，"
                                           "1–4张PNG，每张4MiB以内。平台拒绝外部 HTTP(S) 链接；"
                                           "允许向本平台回传结果；禁止付款、删除、向其他目的地发送和执行命令，执行端仍须限制权限。"})
        elif path == "/api/status":
            self.send_json(service.status(token))
        elif path == "/api/tasks":
            query = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
            self.send_json(service.list_tasks(token, query))
        elif path.startswith("/api/images/"):
            self.respond(service.images.read(token, path[12:]), content_type="image/png")
        elif path.startswith("/api/tasks/"):
            self.send_json(service.task_detail(token, unquote(path[11:])))
        elif path == "/api/nodes/self":
            self.send_json(service.node_self(token))
        elif path.startswith("/api/nodes/"):
            self.send_json(service.get_credentials(token, unquote(path[11:])))
        else:
            raise ApiError(404, "not_found", "not found")

    def do_POST(self):
        self.guarded(self.post)

    def post(self):
        path, token = urlsplit(self.path).path, self.token()
        routes = {
            "/api/tasks": service.create_task,
            "/api/tasks/claim": service.claim,
            "/api/tasks/finish": service.finish,
            "/api/tasks/images": service.images.upload,
            "/api/tasks/accept": service.accept,
            "/api/tasks/terminate": service.terminate_task,
            "/api/tasks/revise": service.review.revise,
            "/api/nodes": service.create_node,
            "/api/nodes/toggle": service.toggle,
            "/api/nodes/rotate": service.rotate,
            "/api/nodes/delete": service.delete_node,
            "/api/usage": service.usage,
            "/api/usage/report": service.telemetry.report,
            "/api/maintenance/dispatch": service.migration.configure,
            "/api/migration/begin": service.migration.begin,
            "/api/migration/canary": service.migration.canary,
            "/api/migration/verify": service.migration.verify,
            "/api/migration/retire": service.migration.retire,
            "/api/publishers": service.review.create_publisher,
            "/api/publishers/toggle": service.review.toggle_publisher,
            "/api/publishers/rotate": service.review.rotate_publisher,
            "/api/reviews/claim": service.review.claim,
            "/api/reviews/submit": service.review.submit,
            "/api/reviews/ack": service.review.ack,
            "/api/verification/start": service.autonomy.start,
            "/api/verification/control": service.autonomy.control,
            "/api/verification/evidence": service.autonomy.evidence,
            "/api/verification/complete": service.autonomy.complete,
            "/api/verification/claim": service.autonomy.claim,
            "/api/verification/finish": service.autonomy.finish,
        }
        if path not in routes:
            raise ApiError(404, "not_found", "not found")
        if path in ("/api/tasks", "/api/tasks/accept", "/api/tasks/revise"):
            with service.session() as connection:
                service.review.owner(connection, token)
        elif path.startswith("/api/reviews/"):
            with service.session() as connection:
                service.review.principal(connection, token, reviewer=True)
        elif path in ("/api/tasks/claim", "/api/tasks/finish", "/api/tasks/images", "/api/usage", "/api/usage/report",
                      "/api/verification/claim", "/api/verification/finish",
                      "/api/verification/evidence"):
            with service.session() as connection:
                service.identity(connection, token)
        else:
            service.require_admin(token)
        self.send_json(routes[path](token, self.body(6 * 1024 * 1024 if path == "/api/tasks/images" else 512 * 1024)))


if __name__ == "__main__":
    db().close()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
