#!/usr/bin/env python3
"""独立规则审核进程。无网络依赖，无执行端凭据，不执行任务中的命令。"""
import argparse
import logging
from pathlib import Path
import signal
import sqlite3
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.is_set():
        try:
            processed = server.service.review.tick()
        except Exception:
            # 不输出任务内容、凭据或 SQL 参数；状态失败不改变业务结果。
            logging.error("review_worker_unavailable")
            try:
                with server.service.session(write=True) as c:
                    c.execute("INSERT OR REPLACE INTO worker_health VALUES('review',?,'degraded','check_failed')",
                              (time.time(),))
            except sqlite3.Error:
                pass
            if args.once:
                return 1
            stop.wait(5)
            continue
        if args.once:
            return 0
        if not processed:
            stop.wait(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
