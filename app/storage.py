"""兼容旧表的增量结构。迁移只添加表/索引，不猜测历史执行归属。"""
import sqlite3

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS tasks(
        id TEXT PRIMARY KEY, title TEXT, details TEXT, assignee TEXT,
        status TEXT, dispatch_id TEXT, result TEXT, created REAL, updated REAL)""",
    """CREATE TABLE IF NOT EXISTS usage(
        account TEXT PRIMARY KEY, pct REAL, reset_at TEXT, reported REAL)""",
    """CREATE TABLE IF NOT EXISTS nodes(
        account TEXT PRIMARY KEY, handle TEXT UNIQUE, token TEXT,
        accept_on INTEGER DEFAULT 1, created REAL)""",
    """CREATE TABLE IF NOT EXISTS node(
        account TEXT PRIMARY KEY, accept_on INTEGER, weekly_limit INTEGER,
        taken_week INTEGER, busy INTEGER)""",
    """CREATE TABLE IF NOT EXISTS node_settings(
        account TEXT PRIMARY KEY, mode TEXT NOT NULL DEFAULT 'unknown',
        credential_version INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS executions(
        attempt_id TEXT PRIMARY KEY, task_id TEXT NOT NULL,
        dispatch_id TEXT NOT NULL UNIQUE, epoch INTEGER NOT NULL,
        executor TEXT NOT NULL, state TEXT NOT NULL,
        claimed REAL NOT NULL, finished REAL, result_digest TEXT,
        FOREIGN KEY(task_id) REFERENCES tasks(id))""",
    """CREATE UNIQUE INDEX IF NOT EXISTS one_running_execution
        ON executions(executor) WHERE state='running'""",
    """CREATE INDEX IF NOT EXISTS tasks_status_created ON tasks(status, created)""",
    """CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
        task_id TEXT, account TEXT, actor TEXT NOT NULL, created REAL NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS events_task ON events(task_id, id)""",
    """CREATE TABLE IF NOT EXISTS usage_meta(
        account TEXT PRIMARY KEY, source TEXT NOT NULL DEFAULT 'manual')""",
    """CREATE TABLE IF NOT EXISTS schema_migrations(
        version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)""",
    """INSERT OR IGNORE INTO schema_migrations VALUES(1, datetime('now'))""",
    """CREATE TABLE IF NOT EXISTS poll_observations(
        source TEXT NOT NULL, account TEXT NOT NULL, credential_key TEXT NOT NULL,
        first_seen REAL NOT NULL, last_seen REAL NOT NULL, poll_count INTEGER NOT NULL,
        PRIMARY KEY(source,account,credential_key))""",
    """INSERT OR IGNORE INTO schema_migrations VALUES(2, datetime('now'))""",
)


def initialize(connection: sqlite3.Connection) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        for statement in SCHEMA:
            connection.execute(statement)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
