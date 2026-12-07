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
