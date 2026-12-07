import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import unittest

from scripts.build_docs import build, render, ROOT, SOURCE, PUBLIC
from scripts.check_docs import check, public_content_check, resolve_link
from scripts.package import source_files, DOCUMENT_FILES, PUBLIC_MARKDOWN
from scripts.check_drift import matches
from tests.support import HTTPCase


class DocumentationTests(unittest.TestCase):
    def test_all_documents_and_generated_pages_are_current(self):
        check()

    def test_renderer_escapes_html_and_rejects_bad_structure(self):
        page = render('# 测试\n\n<script>alert(1)</script>\n\n## 段落\n\n- 项目\n\n```json\n{"x":"<img>"}\n```\n')
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;', page)
        self.assertIn('href="#section-1"', page)
        self.assertIn('&lt;img&gt;', page)
        with self.assertRaises(ValueError):
            render('# 测试\n```json\n{}')
        with self.assertRaises(ValueError):
            render('没有标题')

    def test_out_of_sync_download_and_missing_links_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'docs').mkdir()
            (root / 'app/static').mkdir(parents=True)
            (root / SOURCE).write_text('# 原文\n\n## 说明\n\n正文')
            build(root)
            build(root, check=True)
            (root / PUBLIC).write_text('不同副本')
            with self.assertRaises(ValueError):
                build(root, check=True)
            with self.assertRaises(ValueError):
                resolve_link(root, root / SOURCE, 'missing.md')

    def test_public_content_rejects_internal_details(self):
        public_content_check('# 指南\nAuthorization: Bearer <exec_token>')
        for value in ('/opt/mvp/.env', 'bravo-hk', '/poll/' + 'a' * 48,
                      '"exec_token": "' + 'a' * 48 + '"'):
            with self.subTest(value=value[:15]):
                with self.assertRaises(ValueError):
                    public_content_check(value)

    def test_document_whitelist_and_stable_link_are_checked(self):
        paths = {p.relative_to(ROOT).as_posix() for p in source_files(ROOT)}
        self.assertTrue(set(DOCUMENT_FILES) <= paths)
        self.assertIn(PUBLIC_MARKDOWN, paths)
        self.assertNotIn('docs/source/算力共享平台完整计划-2026-12-06.md', paths)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'app/static').mkdir(parents=True)
            (root / 'app/server.py').write_text('# server')
            (root / 'app/static/private.md').write_text('private')
            with self.assertRaises(ValueError):
                source_files(root)
        expected = {'mode':'package','files':{'README.md':'hash'},'entry':'/app/server.py',
                    'release':'/release','manifest_sha256':'hash','readme_link':'/release/README.md'}
        actual = {**expected, 'services':{'mvp-platform':'active','nginx':'active'}}
        self.assertTrue(matches(expected, actual))
        self.assertFalse(matches(expected, {**actual,'readme_link':None}))
        self.assertFalse(matches(expected, {**actual,'files':{'README.md':'changed'}}))


class DocumentationHTTPTests(HTTPCase):
    def test_public_guide_download_matches_source_and_private_docs_are_denied(self):
        status, page = self.request('GET', '/static/muse-onboarding.html')
        self.assertEqual(status, 200)
        self.assertIn('Muse Together 接入指南', page)
        conn = http.client.HTTPConnection(*self.server.server_address)
        try:
            conn.request('GET','/static/muse-onboarding.md')
            response = conn.getresponse()
            self.assertEqual(response.status,200)
            self.assertEqual(response.getheader('Content-Type'),'text/plain; charset=utf-8')
            self.assertEqual(response.read(), (ROOT / SOURCE).read_bytes())
        finally:
            conn.close()
        for path in ('/README.md','/docs/runbook.md','/static/../README.md',
                     '/static/%2e%2e/%2e%2e/README.md','/static/runbook.md','/static/.env'):
            self.assertEqual(self.request('GET',path)[0],404,path)

    def test_onboarding_text_examples_complete_with_actual_attempt(self):
        import re
        source = (ROOT / SOURCE).read_text()
        examples = [json.loads(value) for value in re.findall(r'```json\n(.*?)\n```',source,re.S)]
        node = self.node()
        task = self.task(node['account'])
        poll = self.request('GET', node['poll_url'])[1]
        self.assertEqual(poll['poll_interval'],30)
        claim = {**examples[0], 'dispatch_id':task['dispatch_id']}
        status, execution = self.request('POST','/api/tasks/claim',claim,node['exec_token'])
        self.assertEqual(status,200)
        result = {**examples[1], 'dispatch_id':task['dispatch_id'], 'attempt_id':execution['attempt_id'],
                  'epoch':execution['epoch'],'result':'合成文本'}
        self.assertEqual(self.request('POST','/api/tasks/finish',result,node['exec_token'])[0],200)
        self.assertEqual(self.request('POST','/api/tasks/finish',result,node['exec_token'])[0],200)
        self.assertEqual(self.task_state(task)['status'],'pending_acceptance')
        self.assertEqual(self.request('POST','/api/tasks/accept',{'id':task['id']},node['exec_token'])[0],401)


class DocumentationRestartTests(unittest.TestCase):
    def test_claimed_and_queued_tasks_survive_real_process_restart(self):
        import os
        import secrets
        import socket
        import sqlite3
        import subprocess
        import sys
        import time
        from urllib.request import Request, ProxyHandler, build_opener
        from urllib.error import URLError
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'restart.db'
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            admin = secrets.token_urlsafe(24)
            env = dict(os.environ, MVP_DB=str(database), EXEC_TOKEN=admin,
                       POLL_HANDLE=secrets.token_urlsafe(24), LEGACY_ACCOUNT='',
                       PORT=str(port), PYTHONDONTWRITEBYTECODE='1')
            opener = build_opener(ProxyHandler({}))
            def request(path, data=None, token=admin):
                req = Request(f'http://127.0.0.1:{port}' + path,
                              data=json.dumps(data).encode() if data is not None else None,
                              headers={'Authorization':'Bearer ' + token, 'Content-Type':'application/json'})
                with opener.open(req, timeout=3) as response:
                    return json.load(response)
            def rows():
                with sqlite3.connect(database) as c:
                    return {name:list(c.execute('SELECT * FROM ' + name + ' ORDER BY 1'))
                            for name in ('tasks','executions','nodes','task_contracts','events')}
            with tempfile.TemporaryFile() as log:
                process = None
                def start():
                    p = subprocess.Popen([sys.executable, str(ROOT/'app/server.py')], env=env,
                                         stdout=log, stderr=log)
                    for _ in range(100):
                        try:
                            request('/api/status')
                            return p
                        except URLError:
                            if p.poll() is not None:
                                raise RuntimeError('test process exited')
                            time.sleep(.02)
                    p.terminate(); p.wait(timeout=5)
                    raise RuntimeError('test process did not start')
                try:
                    process = start()
                    node = request('/api/nodes', {'account':'restart-docs@example.invalid'})
                    running = request('/api/tasks', {'title':'运行中', 'details':'自包含测试', 'assignee':node['account']})
                    queued = request('/api/tasks', {'title':'排队中', 'details':'保留队列', 'assignee':node['account']})
                    claimed = request('/api/tasks/claim', {'dispatch_id':running['dispatch_id']}, node['exec_token'])
                    before = rows()
                    process.terminate(); process.wait(timeout=5)
                    process = start()
                    self.assertEqual(rows(), before)
                    resumed = request('/api/tasks/claim', {'dispatch_id':running['dispatch_id']}, node['exec_token'])
                    self.assertTrue(resumed['already_claimed'])
                    self.assertEqual(resumed['attempt_id'], claimed['attempt_id'])
                    result = {'dispatch_id':running['dispatch_id'], 'attempt_id':claimed['attempt_id'],
                              'epoch':claimed['epoch'], 'result':'原执行的结果'}
                    self.assertEqual(request('/api/tasks/finish', result, node['exec_token']), {'ok':True})
                    self.assertEqual(request('/api/tasks/finish', result, node['exec_token']), {'ok':True})
                    self.assertEqual(request(node['poll_url'])['dispatch_id'], queued['dispatch_id'])
                finally:
                    if process is not None and process.poll() is None:
                        process.terminate(); process.wait(timeout=5)
