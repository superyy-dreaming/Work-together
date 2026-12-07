"""固定回环地址的开发启动器；控制接口不进入发布包。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.common import ROOT, load_app

PROJECT_KEY = hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
STATE_ROOT = Path.home().resolve() / ".local" / "state" / "muse-together" / PROJECT_KEY
DEV = STATE_ROOT / "dev"
ADDRESS = ("127.0.0.1", 18180)
URL = "http://127.0.0.1:18180"
MARKER = {"kind": "muse-together-development", "version": 1}
FILES = {
    "marker.json", "credentials.json", "fixtures.json", "mvp.db",
    "mvp.db-journal", "mvp.db-wal", "mvp.db-shm", "runtime.json", "server.log",
}
OPENER = build_opener(ProxyHandler({}))


def write_json(path: Path, value: object) -> None:
    temporary = path.with_name("." + path.name + "." + secrets.token_hex(8))
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            os.chmod(temporary, 0o600)
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        if path.exists():
            raise FileExistsError(str(path))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def guard_directory(directory: Path) -> None:
    if directory != DEV:
        raise RuntimeError("只允许操作当前项目固定的开发数据目录")
    for path in (DEV, *DEV.parents):
        if path.is_symlink():
            raise RuntimeError(f"开发路径不可为符号链接：{path}")
    if DEV.exists():
        if not DEV.is_dir() or any(p.is_symlink() for p in DEV.iterdir()):
            raise RuntimeError("开发目录或其文件类型异常")
        marker = DEV / "marker.json"
        if not marker.exists() or json.loads(marker.read_text()) != MARKER:
            raise RuntimeError("目录无有效开发标记，拒绝接管或重建")


def provision() -> dict:
    guard_directory(DEV)
    if DEV.exists():
        for name in ("credentials.json", "fixtures.json", "mvp.db"):
            if not (DEV / name).is_file():
                raise RuntimeError("开发数据不完整，请检查后显式 reset")
        return json.loads((DEV / "credentials.json").read_text())
    DEV.mkdir(parents=True, mode=0o700)
    os.chmod(STATE_ROOT, 0o700)
    os.chmod(DEV, 0o700)
    write_json(DEV / "marker.json", MARKER)
    credentials = {
        "admin_token": secrets.token_urlsafe(32),
        "legacy_poll_handle": secrets.token_urlsafe(32),
        "nodes": [
            {"account": "autonomous@example.invalid", "mode": "autonomous",
             "handle": secrets.token_urlsafe(32), "token": secrets.token_urlsafe(32)},
            {"account": "reminder@example.invalid", "mode": "reminder",
             "handle": secrets.token_urlsafe(32), "token": secrets.token_urlsafe(32)},
        ],
    }
    write_json(DEV / "credentials.json", credentials)
    app = load_app(DEV / "mvp.db", credentials["admin_token"],
                   credentials["legacy_poll_handle"], ADDRESS[1])
    connection = app.db()
    try:
        now = time.time()
        for node in credentials["nodes"]:
            connection.execute("INSERT INTO nodes VALUES(?,?,?,?,?)",
                               (node["account"], node["handle"], node["token"], 1, now))
        samples = [
            ("queued", "整理测试说明", None, None),
            ("running", "归纳会议记录", "autonomous@example.invalid", None),
            ("pending_acceptance", "验收摘要样例", "reminder@example.invalid",
             "## 测试摘要\n\n- 这是合成数据，不包含任何生产内容。"),
        ]
        for offset, (status, title, account, result) in enumerate(samples):
            connection.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?)", (
                secrets.token_hex(8), title,
                "请整理为 Markdown 标题和项目列表。输入：合成测试数据。",
                account, status, secrets.token_hex(8), result, now + offset, now + offset,
            ))
        connection.commit()
    finally:
        connection.close()
    os.chmod(DEV / "mvp.db", 0o600)
    write_json(DEV / "fixtures.json", {
        "synthetic": True,
        "note": "mode 由开发元数据初始化到 node_settings；未启动真实 Muse。",
        "nodes": [{"account": n["account"], "mode": n["mode"]} for n in credentials["nodes"]],
        "usage": "未上报，不伪造百分比",
    })
    return credentials


def runtime() -> dict:
    guard_directory(DEV)
    path = DEV / "runtime.json"
    return json.loads(path.read_text()) if path.exists() else {}


def request_control(state: dict, action: str = "health") -> dict:
    request = Request(f"{URL}/__dev__/{action}",
                      data=b"{}" if action == "stop" else None,
                      headers={"Authorization": "Bearer " + state["control_token"]})
    with OPENER.open(request, timeout=2) as response:
        result = json.load(response)
    if result.get("instance") != state["instance"]:
        raise RuntimeError("端口服务身份不匹配，拒绝操作")
    return result


def port_open() -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(ADDRESS) == 0


def start() -> None:
    provision()
    state = runtime()
    if port_open():
        if state:
            request_control(state)
            print(f"开发服务已运行：{URL}")
            return
        raise RuntimeError("18180 已占用，未启动或停止任何其他服务")
    if state:
        (DEV / "runtime.json").unlink()
    with (DEV / "server.log").open("ab") as log:
        os.chmod(DEV / "server.log", 0o600)
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "serve"],
            cwd=ROOT, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"服务启动失败，检查 {DEV / 'server.log'}")
        state = runtime()
        if state:
            try:
                request_control(state)
                print(f"开发服务：{URL}\n测试凭据：{DEV / 'credentials.json'}")
                print("这是独立的本地开发环境，请仅连接合成测试账号。")
                return
            except (URLError, TimeoutError):
                pass
        time.sleep(0.1)
    raise RuntimeError("启动状态未知；检查日志并运行 status，不自动强杀进程")


def serve() -> None:
    credentials = provision()
    app = load_app(DEV / "mvp.db", credentials["admin_token"],
                   credentials["legacy_poll_handle"], ADDRESS[1])
    # 样例模式来自已有开发元数据，只初始化缺失设置，不改已有用户设置。
    connection = app.db()
    try:
        fixtures = json.loads((DEV / "fixtures.json").read_text())
        for node in fixtures.get("nodes", []):
            if connection.execute("SELECT 1 FROM nodes WHERE account=?", (node["account"],)).fetchone():
                connection.execute(
                    "INSERT OR IGNORE INTO node_settings(account,mode) VALUES(?,?)",
                    (node["account"], node["mode"]))
        connection.commit()
    finally:
        connection.close()
    state = {"pid": os.getpid(), "instance": secrets.token_hex(16),
             "control_token": secrets.token_urlsafe(32), "url": URL}

    class LocalHandler(app.H):
        def send_json(self, obj, code=200):
            if self.path == "/api/status" and code == 200 and "summary" in obj:
                obj = {**obj, "environment": "development"}
            super().send_json(obj, code)

        def control(self) -> bool:
            if self.headers.get("Authorization") != "Bearer " + state["control_token"]:
                self.send_json({"error": "unauthorized"}, 401)
                return False
            self.send_json({"instance": state["instance"], "environment": "development"})
            return True

        def do_GET(self):
            if self.path == "/__dev__/health":
                self.control()
            else:
                super().do_GET()

        def do_POST(self):
            if self.path == "/__dev__/stop":
                if self.control():
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                super().do_POST()

    server = ThreadingHTTPServer(ADDRESS, LocalHandler)
    worker = subprocess.Popen(
        [sys.executable, str(ROOT / "app/worker.py")], cwd=ROOT,
        env=dict(os.environ, MVP_DB=str(DEV / "mvp.db"), EXEC_TOKEN="", POLL_HANDLE="",
                 LEGACY_ACCOUNT="", PORT="0", PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=""),
    )
    try:
        write_json(DEV / "runtime.json", state)
        server.serve_forever(poll_interval=0.1)
    finally:
        worker.terminate()
        worker.wait(timeout=10)
        server.server_close()
        if runtime().get("instance") == state["instance"]:
            (DEV / "runtime.json").unlink()


def stop() -> None:
    state = runtime()
    if not port_open():
        if state:
            (DEV / "runtime.json").unlink()
        print("开发服务未运行")
        return
    if not state:
        raise RuntimeError("无开发服务身份记录，不操作占用端口的进程")
    request_control(state, "stop")
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not port_open() and not (DEV / "runtime.json").exists():
            print("开发服务已停止")
            return
        time.sleep(0.1)
    raise RuntimeError("停止尚未确认，不强杀；请检查 status 和日志")


def reset() -> None:
    guard_directory(DEV)
    if port_open() or (DEV / "runtime.json").exists():
        raise RuntimeError("请先运行 stop，确认开发服务已停止")
    if DEV.exists():
        entries = list(DEV.iterdir())
        if any(p.name not in FILES or not p.is_file() for p in entries):
            raise RuntimeError("开发目录含非管理文件，拒绝重建")
        for path in entries:
            path.unlink()
        DEV.rmdir()
    provision()
    print("开发样例已重建，测试凭据已更换")


def main() -> int:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "stop", "status", "reset", "serve", "paths"))
    parser.add_argument("--confirm-dev-reset", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "reset":
            if not args.confirm_dev_reset:
                parser.error("重建仅限固定开发数据目录；必须加 --confirm-dev-reset")
            reset()
        elif args.command == "paths":
            print(json.dumps({"state_root": str(STATE_ROOT), "dev": str(DEV),
                              "database": str(DEV / "mvp.db"),
                              "credentials": str(DEV / "credentials.json")}, indent=2))
        elif args.command == "status":
            state = runtime()
            if state and port_open():
                request_control(state)
                print(f"开发服务运行中：{URL}，pid={state['pid']}")
            elif port_open():
                raise RuntimeError("端口被未知服务占用")
            else:
                print("开发服务未运行")
        else:
            {"start": start, "stop": stop, "serve": serve}[args.command]()
        return 0
    except (RuntimeError, OSError, ValueError, sqlite3.Error, HTTPError) as error:
        print(f"错误：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
