"""一致性备份及隔离恢复校验；拒绝覆盖任何已有目标。"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time


def read_only(path: Path) -> sqlite3.Connection:
    if path.is_symlink() or not path.is_file():
        raise ValueError("源必须是存在的普通数据库文件，不能是符号链接")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)


def inspect(connection: sqlite3.Connection) -> dict:
    checks = [row[0] for row in connection.execute("PRAGMA integrity_check")]
    if checks != ["ok"]:
        raise RuntimeError(f"数据库完整性检查失败：{checks}")
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("数据库存在外键约束错误")
    tables = {}
    for (name,) in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ):
        quoted = '"' + name.replace('"', '""') + '"'
        tables[name] = connection.execute("SELECT COUNT(*) FROM " + quoted).fetchone()[0]
    digest = hashlib.sha256()
    for line in connection.iterdump():
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
    return {"integrity": "ok", "tables": tables, "logical_sha256": digest.hexdigest()}


def snapshot(source: Path, destination: Path, timeout: float = 30.0) -> dict:
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("源与目标不得相同")
    if destination.is_symlink() or destination.exists():
        raise FileExistsError("目标已存在，拒绝覆盖")
    if not destination.parent.is_dir() or destination.parent.is_symlink():
        raise ValueError("目标目录必须存在且不能为符号链接")
    # 先验证源，再以 O_EXCL 建立新文件，避免误覆盖业务库。
    with closing(read_only(source)) as origin:
        descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(descriptor)
        os.chmod(destination, 0o600)
        started = time.monotonic()

        def progress(status, remaining, total):
            if time.monotonic() - started > timeout:
                raise TimeoutError("备份未在限定时间内完成，目标不可用于恢复")

        try:
            with closing(sqlite3.connect(destination)) as target:
                origin.backup(target, pages=128, progress=progress, sleep=0.05)
                return inspect(target)
        except BaseException:
            # 仅移除本次 O_EXCL 创建的未完成目标；不触碰源。
            destination.unlink(missing_ok=True)
            raise


def restore_check(source: Path, destination: Path) -> dict:
    # source 必须是已完成且不再变化的快照，不能用此比较活跃业务数据库。
    with closing(read_only(source)) as origin:
        before = inspect(origin)
    restored = snapshot(source, destination)
    if restored != before:
        raise RuntimeError("恢复副本与源快照不一致；保留副本供排查，不可发布")
    return {"verified": True, **restored}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("snapshot", "restore-check"))
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    try:
        operation = snapshot if args.command == "snapshot" else restore_check
        print(json.dumps(operation(args.source, args.destination), ensure_ascii=False))
        return 0
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as error:
        print(f"备份或校验失败：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
