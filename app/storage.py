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
    """CREATE TABLE IF NOT EXISTS publishers(
        account TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL,
        reviewer TEXT NOT NULL, reviewer_hash TEXT UNIQUE NOT NULL,
        handle_hash TEXT UNIQUE NOT NULL, version INTEGER NOT NULL,
        enabled INTEGER NOT NULL, created REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS task_contracts(
        task_id TEXT PRIMARY KEY REFERENCES tasks(id), publisher TEXT REFERENCES publishers(account),
        policy TEXT NOT NULL, criteria TEXT NOT NULL,
        criteria_version INTEGER NOT NULL, policy_version INTEGER NOT NULL, created REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS review_jobs(
        id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
        attempt_id TEXT NOT NULL, result_digest TEXT NOT NULL,
        criteria_version INTEGER NOT NULL, policy_version INTEGER NOT NULL,
        state TEXT NOT NULL, checks TEXT, advice TEXT, decision TEXT, actor TEXT,
        created REAL NOT NULL, updated REAL NOT NULL,
        UNIQUE(task_id,attempt_id,result_digest,criteria_version,policy_version))""",
    """CREATE INDEX IF NOT EXISTS review_pending ON review_jobs(state,created)""",
    """CREATE TABLE IF NOT EXISTS review_decisions(
        id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES review_jobs(id),
        decision TEXT NOT NULL, actor TEXT NOT NULL, created REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS review_inbox(
        id TEXT PRIMARY KEY, publisher TEXT NOT NULL REFERENCES publishers(account),
        job_id TEXT NOT NULL REFERENCES review_jobs(id), kind TEXT NOT NULL,
        receipt TEXT, acknowledged REAL, created REAL NOT NULL,
        UNIQUE(job_id,kind))""",
    """CREATE TABLE IF NOT EXISTS worker_health(
        name TEXT PRIMARY KEY, last_seen REAL NOT NULL, state TEXT NOT NULL, code TEXT)""",
    """CREATE TABLE IF NOT EXISTS autonomy_sessions(
        id TEXT PRIMARY KEY, account TEXT NOT NULL REFERENCES nodes(account),
        credential_version INTEGER NOT NULL, adapter TEXT NOT NULL,
        policy_version INTEGER NOT NULL, scope TEXT NOT NULL, budget TEXT NOT NULL,
        created REAL NOT NULL, revoked REAL, paused INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS autonomy_enrollment(
        account TEXT PRIMARY KEY REFERENCES nodes(account), session_id TEXT REFERENCES autonomy_sessions(id),
        requested_mode TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS autonomy_trials(
        id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES autonomy_sessions(id),
        sequence INTEGER NOT NULL, challenge TEXT NOT NULL, details TEXT NOT NULL,
        expected TEXT NOT NULL, state TEXT NOT NULL, claimed REAL, finished REAL,
        result_digest TEXT, passed INTEGER, claim_count INTEGER NOT NULL DEFAULT 0,
        finish_count INTEGER NOT NULL DEFAULT 0, UNIQUE(session_id,sequence))""",
    """CREATE TABLE IF NOT EXISTS autonomy_evidence(
        id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES autonomy_sessions(id),
        gate TEXT NOT NULL, source TEXT NOT NULL, payload TEXT NOT NULL,
        actor TEXT NOT NULL, created REAL NOT NULL)""",
    """INSERT OR IGNORE INTO schema_migrations VALUES(3, datetime('now'))""",
    """CREATE TABLE IF NOT EXISTS image_tasks(
        task_id TEXT PRIMARY KEY REFERENCES tasks(id), spec TEXT NOT NULL,
        authorized_by TEXT NOT NULL, credential_version INTEGER NOT NULL, created REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS image_artifacts(
        id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES image_tasks(task_id),
        attempt_id TEXT NOT NULL REFERENCES executions(attempt_id), slot INTEGER NOT NULL,
        width INTEGER NOT NULL, height INTEGER NOT NULL, size INTEGER NOT NULL,
        sha256 TEXT NOT NULL, alt TEXT NOT NULL, data BLOB NOT NULL,
        created REAL NOT NULL, mime TEXT NOT NULL, UNIQUE(task_id,slot))""",
    """INSERT OR IGNORE INTO schema_migrations VALUES(4, datetime('now'))""",
    """CREATE TABLE IF NOT EXISTS identity_aliases(
        alias TEXT PRIMARY KEY, account TEXT NOT NULL REFERENCES nodes(account), created REAL NOT NULL, actor TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS dispatch_control(
        id INTEGER PRIMARY KEY CHECK(id=1), frozen INTEGER NOT NULL, allowed_dispatch TEXT,
        version INTEGER NOT NULL, reason TEXT NOT NULL, updated REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS legacy_migration(
        id INTEGER PRIMARY KEY CHECK(id=1), account TEXT NOT NULL REFERENCES nodes(account), state TEXT NOT NULL,
        started REAL NOT NULL, credential_version INTEGER NOT NULL, admin_fingerprint TEXT NOT NULL,
        handle_fingerprint TEXT NOT NULL, verified_task TEXT, verified_at REAL, retired_at REAL, evidence TEXT, canary_dispatch TEXT)""",
    """CREATE TABLE IF NOT EXISTS usage_samples(
        account TEXT NOT NULL REFERENCES nodes(account), sample_id TEXT NOT NULL,
        credential_version INTEGER NOT NULL, sampled_at REAL NOT NULL, received_at REAL NOT NULL,
        state TEXT NOT NULL, source TEXT NOT NULL, adapter TEXT NOT NULL, payload TEXT NOT NULL,
        digest TEXT NOT NULL, PRIMARY KEY(account,sample_id))""",
    """CREATE INDEX IF NOT EXISTS usage_samples_latest ON usage_samples(account,credential_version,sampled_at DESC)""",
    """INSERT OR IGNORE INTO schema_migrations VALUES(5, datetime('now'))""",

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
