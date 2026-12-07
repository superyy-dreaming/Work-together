"""轮询观测与历史执行证据，不参与调度或执行状态迁移。"""
from contextlib import closing
import hashlib
import logging
import sqlite3
import threading
import time


RECENT_SECONDS = 180


def credential_key(handle: str) -> str:
    return hashlib.sha256(handle.encode()).hexdigest()


class Presence:
    def __init__(self, connection):
        self.connection = connection
        self.lock = threading.Lock()
        self.errors = {}

    def record(self, source: str, account: str, key: str, seen: float) -> None:
        """业务读取结束后独立写入；锁竞争时放弃本次观测，不等待业务事务。"""
        identity = (source, account, key)
        # 串行更新进程内健康状态，避免较早的失败覆盖较晚的成功。
        with self.lock:
            try:
                with closing(self.connection()) as connection:
                    connection.execute("PRAGMA busy_timeout=0")
                    with connection:
                        connection.execute(
                            """INSERT INTO poll_observations
                               (source,account,credential_key,first_seen,last_seen,poll_count)
                               VALUES(?,?,?,?,?,1)
                               ON CONFLICT(source,account,credential_key) DO UPDATE SET
                               first_seen=MIN(first_seen,excluded.first_seen),
                               last_seen=MAX(last_seen,excluded.last_seen),poll_count=poll_count+1""",
                            (*identity, seen, seen))
                self.errors.pop(identity, None)
            except (sqlite3.Error, OSError):
                self.errors[identity] = time.time()
                logging.getLogger(__name__).warning("poll_observation_unavailable")

    def snapshot(self, connection, source: str, account: str, key: str, now: float) -> dict:
        with self.lock:
            error_at = self.errors.get((source, account, key))
        try:
            row = connection.execute(
                """SELECT first_seen,last_seen,poll_count FROM poll_observations
                   WHERE source=? AND account=? AND credential_key=?""",
                (source, account, key)).fetchone()
        except sqlite3.Error:
            row, error_at = None, now
        last_seen = row["last_seen"] if row else None
        state = ("unavailable" if error_at else "never" if last_seen is None
                 else "recent" if 0 <= now - last_seen <= RECENT_SECONDS else "stale")
        return {"state": state, "last_poll_at": last_seen,
                "first_poll_at": row["first_seen"] if row else None,
                "poll_count": row["poll_count"] if row else 0,
                "observation_error_at": error_at, "recent_seconds": RECENT_SECONDS}


def execution_evidence(connection, account: str) -> dict:
    """独立展示历史领取和最近回传任务，不能认定当前凭据或自主模式已验证。"""
    claimed = connection.execute(
        """SELECT task_id,claimed FROM executions WHERE executor=?
           ORDER BY claimed DESC,attempt_id DESC LIMIT 1""", (account,)).fetchone()
    completed = connection.execute(
        """SELECT e.task_id,e.claimed,e.finished,
           (SELECT MAX(v.created) FROM events v
            WHERE v.task_id=e.task_id AND v.kind='task_accepted') AS accepted_at
           FROM executions e JOIN tasks t ON t.id=e.task_id
           WHERE e.executor=? AND e.state='completed' AND e.finished IS NOT NULL
           ORDER BY e.finished DESC,e.attempt_id DESC LIMIT 1""", (account,)).fetchone()
    return {"last_claim": dict(claimed) if claimed else None,
            "last_completed": dict(completed) if completed else None}
