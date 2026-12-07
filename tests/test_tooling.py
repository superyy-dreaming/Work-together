from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from scripts import dev
from scripts.common import load_app
from scripts.package import source_files
from scripts.sqlite_backup import restore_check, snapshot
from scripts.check_drift import matches


class ToolingTests(unittest.TestCase):
    def test_worker_is_part_of_production_drift_baseline(self):
        expected = {"mode": "package", "files": {}, "entry": "/app/server.py",
                    "release": "/app", "manifest_sha256": "hash",
                    "worker": {"entry": "/app/worker.py", "unit_sha256": "unit"}}
        actual = {**expected, "services": {"mvp-platform": "active", "nginx": "active", "mvp-review": "active"}}
        self.assertTrue(matches(expected, actual))
        self.assertFalse(matches(expected, {**actual, "worker": {"entry": "/wrong", "unit_sha256": "unit"}}))
        self.assertFalse(matches(expected, {**actual, "services": {"mvp-platform": "active", "nginx": "active", "mvp-review": "failed"}}))
        protected = {**expected, "nginx": {"path": "/etc/nginx/sites-available/mvp", "sha256": "site"}}
        self.assertTrue(matches(protected, {**actual, "nginx": protected["nginx"]}))
        self.assertFalse(matches(protected, actual))
        self.assertFalse(matches(protected, {**actual, "nginx": {"path": "/elsewhere", "sha256": "site"}}))

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="muse-tools-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def test_environment_isolation_and_restoration(self):
        inherited = {"MVP_DB": "/never-touch/production.db", "EXEC_TOKEN": "inherited",
                     "POLL_HANDLE": "inherited", "PORT": "18080", "LEGACY_ACCOUNT": "production"}
        with patch.dict(os.environ, inherited):
            app = load_app(self.root / "isolated.db", "test-token", "test-handle", 18180)
            self.assertEqual(app.DB, str(self.root / "isolated.db"))
            self.assertEqual((app.EXEC_TOKEN, app.POLL_HANDLE, app.PORT),
                             ("test-token", "test-handle", 18180))
            self.assertEqual(app.LEGACY_ACCOUNT, "")
            self.assertEqual({key: os.environ[key] for key in inherited}, inherited)

    def test_drift_requires_whole_release_and_running_entry(self):
        expected = {"mode": "package", "files": {"app/server.py": "source", "app/static/app.js": "js"},
                    "entry": "/opt/mvp/current/app/server.py", "release": "/opt/mvp/releases/example",
                    "manifest_sha256": "manifest"}
        actual = {**expected, "services": {"mvp-platform": "active", "nginx": "active"},
                  "unexpected": []}
        self.assertTrue(matches(expected, actual))
        for change in ({"files": {"app/server.py": "source"}},
                       {"entry": "/opt/mvp/server.py"}, {"release": "/elsewhere"},
                       {"manifest_sha256": "changed"}, {"unexpected": ["app/static/.env"]},
                       {"services": {"mvp-platform": "failed", "nginx": "active"}}):
            with self.subTest(change=change):
                self.assertFalse(matches(expected, {**actual, **change}))

    def test_seed_preserves_data_and_credentials(self):
        directory = self.root / ".local/dev"
        with patch.object(dev, "STATE_ROOT", directory.parent), patch.object(dev, "DEV", directory):
            initial = dev.provision()
            with closing(sqlite3.connect(directory / "mvp.db")) as connection:
                connection.execute("UPDATE tasks SET title='保留用户修改'")
                connection.commit()
            self.assertEqual(dev.provision(), initial)
            with closing(sqlite3.connect(directory / "mvp.db")) as connection:
                self.assertEqual(connection.execute(
                    "SELECT COUNT(*) FROM tasks WHERE title='保留用户修改'").fetchone()[0], 3)
            self.assertEqual(len(initial["nodes"]), 2)
            self.assertEqual({n["mode"] for n in initial["nodes"]}, {"autonomous", "reminder"})

    def test_reset_rejects_unmanaged_or_linked_directory(self):
        directory = self.root / ".local/dev"
        directory.mkdir(parents=True)
        sentinel = directory / "important.txt"
        sentinel.write_text("retain")
        with patch.object(dev, "STATE_ROOT", directory.parent), patch.object(dev, "DEV", directory):
            with self.assertRaises(RuntimeError):
                dev.reset()
            self.assertEqual(sentinel.read_text(), "retain")
        link = self.root / "linked"
        link.symlink_to(directory)
        with patch.object(dev, "DEV", link):
            with self.assertRaises(RuntimeError):
                dev.guard_directory(link)

    def test_reset_requires_stopped_service_and_keeps_outside_files(self):
        directory = self.root / ".local/dev"
        sentinel = self.root / "production.db"
        sentinel.write_text("retain")
        with patch.object(dev, "STATE_ROOT", directory.parent), patch.object(dev, "DEV", directory):
            before = dev.provision()
            with patch.object(dev, "port_open", return_value=True):
                with self.assertRaises(RuntimeError):
                    dev.reset()
            with patch.object(dev, "port_open", return_value=False):
                dev.reset()
            after = json.loads((directory / "credentials.json").read_text())
            self.assertNotEqual(before["admin_token"], after["admin_token"])
            self.assertEqual(sentinel.read_text(), "retain")

    def test_sqlite_backup_includes_wal_and_excludes_uncommitted_data(self):
        source = self.root / "live.db"
        with closing(sqlite3.connect(source)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("CREATE TABLE evidence(id INTEGER)")
            connection.execute("INSERT INTO evidence VALUES(1)")
            connection.commit()
            connection.execute("INSERT INTO evidence VALUES(2)")
            backup = self.root / "snapshot.db"
            report = snapshot(source, backup)
            self.assertEqual(report["tables"], {"evidence": 1})
            restored = restore_check(backup, self.root / "restored.db")
            self.assertTrue(restored["verified"])
            self.assertEqual(report["logical_sha256"], restored["logical_sha256"])
            connection.rollback()

    def test_sqlite_backup_refuses_overwrite_and_missing_source(self):
        source = self.root / "source.db"
        with closing(sqlite3.connect(source)) as connection:
            connection.execute("CREATE TABLE evidence(id INTEGER)")
            connection.commit()
        before = source.read_bytes()
        with self.assertRaises(ValueError):
            snapshot(source, source)
        target = self.root / "keep.db"
        target.write_bytes(b"retain")
        with self.assertRaises(FileExistsError):
            snapshot(source, target)
        with self.assertRaises(ValueError):
            snapshot(self.root / "missing.db", self.root / "absent.db")
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(target.read_bytes(), b"retain")
        self.assertFalse((self.root / "absent.db").exists())

    def test_package_allowlist_excludes_secrets_and_rejects_links(self):
        app = self.root / "app"
        static = app / "static"
        static.mkdir(parents=True)
        (app / "server.py").write_text("# sample")
        (app / ".env").write_text("secret")
        (app / "mvp.db").write_text("data")
        (static / "style.css").write_text("body{}")
        self.assertEqual([p.name for p in source_files(self.root)], ["server.py", "style.css"])
        (static / "secrets.json").write_text("{}")
        with self.assertRaises(ValueError):
            source_files(self.root)
        (static / "secrets.json").unlink()
        (static / "evil.js").symlink_to(app / ".env")
        with self.assertRaises(ValueError):
            source_files(self.root)
