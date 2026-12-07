from datetime import datetime, timezone
import hashlib
import time
from tests.support import HTTPCase
from app.identity import LEGACY
from app.telemetry import Telemetry


class MigrationTests(HTTPCase):
    def setUp(self):
        super().setUp()
        self.node_config = self.node('unified@example.invalid')

    def control(self, frozen, allowed=None):
        with self.app.service.session() as c:
            control = self.app.service.migration.control(c)
        return self.request('POST', '/api/maintenance/dispatch', {
            'frozen': frozen, 'allowed_dispatch': allowed, 'version': control['version'], 'reason': 'isolated test'}, self.admin)

    def begin(self):
        self.assertEqual(self.control(True)[0], 200)
        result = self.request('POST', '/api/migration/begin', {
            'account': self.node_config['account'], 'confirm_same_identity': True}, self.admin)
        self.assertEqual(result[0], 200, result)
        return result[1]

    def test_alias_preserves_history_and_slot(self):
        old = self.task()
        self.assertEqual(self.claim(old, self.admin)[0], 200)
        self.assertEqual(self.finish(old, self.admin)[0], 200)
        self.begin()
        with self.app.service.session() as c:
            self.assertEqual(c.execute('SELECT executor FROM executions WHERE task_id=?', (old['id'],)).fetchone()[0], LEGACY)
        # 旧凭据可以恢复同一个已完成执行，新凭据也可幂等确认结果，不创建第二代。
        self.assertTrue(self.claim(old, self.node_config['exec_token'])[1]['already_claimed'])
        self.assertEqual(self.finish(old, self.node_config['exec_token'])[0], 200)
        detail = self.request('GET', '/api/tasks/' + old['id'], token=self.admin)[1]
        self.assertEqual(detail['task']['canonical_executor'], self.node_config['account'])
        self.assertIsNone(self.request('GET', '/api/status', token=self.admin)[1]['legacy_connection'])

    def test_freeze_canary_and_old_route_rejection(self):
        self.begin()
        task = self.task(self.node_config['account'])
        self.assertEqual(self.claim(task, self.node_config['exec_token'])[1]['code'], 'migration_verification_pending')
        self.assertEqual(self.request('POST', '/api/migration/canary', {'dispatch_id': task['dispatch_id']}, self.admin)[0], 200)
        self.assertEqual(self.control(True, task['dispatch_id'])[0], 200)
        self.assertFalse(self.request('GET', '/poll/' + self.handle)[1]['has_task'])
        self.assertEqual(self.claim(task, self.admin)[1]['code'], 'legacy_retiring')
        self.assertTrue(self.request('GET', self.node_config['poll_url'])[1]['has_task'])
        self.assertEqual(self.claim(task, self.node_config['exec_token'])[0], 200)
        self.control(False)
        another = self.task(self.node_config['account'])
        self.assertEqual(self.claim(another, self.node_config['exec_token'])[1]['code'], 'migration_verification_pending')
        self.control(True)
        self.assertEqual(self.finish(task, self.node_config['exec_token'])[0], 200)
        self.assertEqual(self.claim(task, self.node_config['exec_token'])[0], 200)

    def test_requires_freeze_no_running_and_target_confirmation(self):
        body = {'account': self.node_config['account'], 'confirm_same_identity': True}
        self.assertEqual(self.request('POST', '/api/migration/begin', body, self.admin)[1]['code'], 'freeze_required')
        task = self.task()
        self.claim(task, self.admin)
        self.control(True)
        self.assertEqual(self.request('POST', '/api/migration/begin', body, self.admin)[1]['code'], 'identity_busy')
        self.finish(task, self.admin)
        self.assertEqual(self.request('POST', '/api/migration/begin', body, self.admin)[0], 200)
        self.assertEqual(self.request('POST', '/api/migration/begin', body, self.admin)[0], 200)
        body['account'] = 'other@example.invalid'
        self.assertEqual(self.request('POST', '/api/migration/begin', body, self.admin)[0], 409)

    def test_verification_retirement_and_admin_separation(self):
        self.begin()
        task = self.task(self.node_config['account'])
        self.request('POST', '/api/migration/canary', {'dispatch_id': task['dispatch_id']}, self.admin)
        self.control(True, task['dispatch_id'])
        self.request('GET', self.node_config['poll_url'])
        self.request('GET', self.node_config['poll_url'])
        self.claim(task, self.node_config['exec_token'])
        self.finish(task, self.node_config['exec_token'])
        verify = {'task_id': task['id'], 'natural_poll_confirmed': True, 'natural_poll_evidence': 'Synthetic test only'}
        self.assertEqual(self.request('POST', '/api/migration/verify', verify, self.admin)[0], 409)
        self.request('POST', '/api/tasks/accept', {'id': task['id']}, self.admin)
        self.assertTrue(self.request('GET', '/api/status', token=self.admin)[1]['migration']['link_ready'])
        self.assertEqual(self.request('POST', '/api/migration/verify', verify, self.admin)[0], 200)
        self.assertEqual(self.request('POST', '/api/migration/retire', {'old_hook_stopped': True}, self.admin)[0], 409)
        previous = self.admin
        self.admin = 'new-isolated-admin-token'
        self.app.service.admin_token = self.admin
        self.app.service.poll_handle = ''
        self.assertEqual(self.request('POST', '/api/migration/retire', {'old_hook_stopped': True}, self.admin)[0], 200)
        self.assertEqual(self.request('GET', '/poll/' + self.handle)[0], 410)
        self.assertEqual(self.claim(task, previous)[0], 401)
        self.assertEqual(self.claim(task, self.admin)[1]['code'], 'admin_not_executor')
        self.assertEqual(self.claim(task, self.node_config['exec_token'])[0], 200)
        self.assertEqual(self.request('GET', '/api/status', token=self.admin)[0], 200)

    def test_link_success_releases_normal_queue_without_claiming_natural_verification(self):
        self.begin()
        old_queue = self.task(self.node_config['account'])
        canary = self.task(self.node_config['account'])
        self.request('POST', '/api/migration/canary', {'dispatch_id': canary['dispatch_id']}, self.admin)
        self.control(False)
        self.assertEqual(self.request('GET', self.node_config['poll_url'])[1]['dispatch_id'], canary['dispatch_id'])
        self.claim(canary, self.node_config['exec_token'])
        self.finish(canary, self.node_config['exec_token'])
        self.request('POST', '/api/tasks/accept', {'id': canary['id']}, self.admin)
        self.assertEqual(self.request('GET', self.node_config['poll_url'])[1]['dispatch_id'], old_queue['dispatch_id'])
        self.assertEqual(self.claim(old_queue, self.node_config['exec_token'])[0], 200)
        migration = self.request('GET', '/api/status', token=self.admin)[1]['migration']
        self.assertTrue(migration['link_ready'])
        self.assertEqual(migration['state'], 'migrating')
        self.assertIsNone(migration['verified_at'])
        self.assertEqual(self.request('POST', '/api/migration/retire', {'old_hook_stopped': True}, self.admin)[0], 409)

    def test_unified_identity_cannot_self_review(self):
        old = self.task()
        self.claim(old, self.admin)
        self.finish(old, self.admin)
        self.begin()
        _, pub = self.request('POST', '/api/publishers', {
            'account': self.node_config['account'], 'reviewer': 'reviewer@example.invalid'}, self.admin)
        with self.app.service.session(write=True) as c:
            c.execute('UPDATE task_contracts SET publisher=? WHERE task_id=?', (self.node_config['account'], old['id']))
        self.assertEqual(self.request('POST', '/api/tasks/accept', {'id': old['id']}, pub['publisher_token'])[1]['code'], 'self_review')

    def test_node_self_and_control_do_not_leak_credentials(self):
        status, data = self.request('GET', '/api/nodes/self', token=self.node_config['exec_token'])
        self.assertEqual(status, 200)
        self.assertEqual(data['account'], self.node_config['account'])
        self.assertNotIn(self.node_config['exec_token'], str(data))
        self.assertEqual(self.request('POST', '/api/maintenance/dispatch', {'frozen': True}, self.node_config['exec_token'])[0], 401)
        self.assertEqual(self.request('GET', '/api/nodes/self', token=self.admin)[0], 403)


class UsageTests(HTTPCase):
    def setUp(self):
        super().setUp()
        self.worker = self.node()
        self.now = time.time()

    def sample(self, **overrides):
        result = {'sample_id': 'test-1', 'credential_version': 1, 'sampled_at': self.now, 'state': 'ok',
                  'source': 'isolated-test-fixture', 'source_type': 'structured_tool', 'adapter_version': 'test-v1',
                  'period': 'weekly', 'metering': 'metered', 'used_pct': 23,
                  'reset_at': datetime.fromtimestamp(self.now+86400, timezone.utc).isoformat()}
        result.update(overrides)
        return result

    def send(self, body, token=None):
        return self.request('POST', '/api/usage/report', body, token or self.worker['exec_token'])

    def current(self):
        return self.request('GET', '/api/status', token=self.admin)[1]['nodes'][0]['usage_status']

    def test_unknown_then_structured_then_failure_preserves_reading(self):
        self.assertEqual(self.current()['state'], 'not_connected')
        self.assertEqual(self.send(self.sample())[0], 200)
        self.assertEqual(self.current()['remaining_pct'], 77)
        failure = {k:v for k,v in self.sample(sample_id='fail', sampled_at=self.now+1, state='unavailable').items()
                   if k not in ('source_type','period','metering','used_pct','reset_at')}
        self.assertEqual(self.send(failure)[0], 200)
        self.assertEqual(self.current()['state'], 'unavailable')
        self.assertEqual(self.current()['remaining_pct'], 77)
        self.assertEqual(self.send(self.sample(sample_id='next', sampled_at=self.now+2, used_pct=24))[0], 200)
        self.assertEqual(self.current()['state'], 'recent')

    def test_duplicate_conflict_and_out_of_order(self):
        self.assertEqual(self.send(self.sample())[0], 200)
        self.assertTrue(self.send(self.sample())[1]['duplicate'])
        self.assertEqual(self.send(self.sample(used_pct=90))[1]['code'], 'sample_conflict')
        self.assertEqual(self.send(self.sample(sample_id='old', sampled_at=self.now-50, used_pct=5))[0], 200)
        self.assertEqual(self.current()['used_pct'], 23)

    def test_reset_and_aging_and_separate_extra(self):
        self.assertEqual(self.send(self.sample(additional={'remaining': 3000000000, 'unit': 'tokens'}))[0], 200)
        with self.app.service.session() as c:
            aged = Telemetry.snapshot(c, self.worker['account'], 1, self.now+1900)
            expired = Telemetry.snapshot(c, self.worker['account'], 1, self.now+90000)
        self.assertEqual(aged['state'], 'stale')
        self.assertEqual(aged['remaining_pct'], 77)
        self.assertEqual(expired['state'], 'reset_due')
        self.assertIsNone(expired['remaining_pct'])
        self.assertEqual(expired['last_remaining_pct'], 77)
        self.assertEqual(expired['additional']['remaining'], 3000000000)

    def test_identity_source_invalid_values_and_version(self):
        for delta in ({'used_pct':-1}, {'used_pct':101}, {'used_pct':True}, {'used_pct':'23'},
                      {'source_type':'screenshot'}, {'reset_at':'2030-01-01'},
                      {'sampled_at':self.now+9999}, {'metering':'unknown'}, {'additional':{'remaining':-1,'unit':'tokens'}}):
            with self.subTest(delta=delta):
                self.assertEqual(self.send(self.sample(**delta))[0], 400)
        self.assertEqual(self.send(self.sample(account='other'))[0], 403)
        self.assertEqual(self.send(self.sample(credential_version=2))[0], 409)
        self.assertEqual(self.send(self.sample(), self.admin)[0], 403)
        self.assertEqual(self.send(self.sample(metering='unmetered', used_pct=None))[0], 200)
        self.assertIsNone(self.current()['remaining_pct'])

    def test_zero_hundred_and_legacy_label(self):
        self.request('POST','/api/usage',{'pct':23},self.worker['exec_token'])
        self.assertEqual(self.current()['provenance'], 'legacy_report')
        self.assertEqual(self.current()['remaining_pct'], 77)
        for used in (0, 100):
            self.assertEqual(self.send(self.sample(sample_id=str(used), sampled_at=self.now+used, used_pct=used))[0], 200)
            self.assertEqual(self.current()['remaining_pct'],100-used)

    def test_telemetry_does_not_occupy_slots_or_change_tasks(self):
        task=self.task(self.worker['account'])
        self.claim(task,self.worker['exec_token'])
        self.send(self.sample())
        self.assertEqual(self.task_state(task)['status'],'running')
        self.assertEqual(self.request('GET','/api/nodes/self',token=self.worker['exec_token'])[1]['execution']['running'],1)

class CollectorTests(HTTPCase):
    def test_no_source_reports_unsupported_and_coalesces(self):
        import json
        from pathlib import Path
        from scripts.collect_usage import run
        worker = self.node()
        root = Path(self.temporary.name)
        config = root / 'config.json'
        config.write_text(json.dumps({'account':worker['account'], 'exec_token':worker['exec_token'],
                                     'platform_url': 'http://%s:%s' % self.server.server_address}))
        config.chmod(0o600)
        self.assertEqual(run(config, root/'state')['state'], 'reported')
        self.assertEqual(run(config, root/'state')['state'], 'coalesced')
        status = self.request('GET','/api/status',token=self.admin)[1]['nodes'][0]['usage_status']
        self.assertEqual(status['state'],'unsupported')
        self.assertIsNone(status['remaining_pct'])

    def test_explicit_structured_source_and_failed_delivery_spool(self):
        import json
        import sys
        from pathlib import Path
        from scripts.collect_usage import run
        worker = self.node()
        root = Path(self.temporary.name)
        config = root/'config.json'
        value = {'account': worker['account'], 'metering':'metered', 'period':'weekly', 'used_pct':40}
        config.write_text(json.dumps({'account':worker['account'], 'exec_token':worker['exec_token'],
            'platform_url':'http://%s:%s'%self.server.server_address, 'usage_source':{
                'name':'isolated-fixture','version':'v1','type':'structured_tool','no_model_call':True,
                'command':[sys.executable, '-c', 'print('+repr(json.dumps(value))+')']}}))
        config.chmod(0o600)
        from app.domain import ApiError
        original = self.app.service.telemetry.report
        def lost_response(token, data):
            original(token, data)
            raise ApiError(503, 'simulated_loss', 'test')
        self.app.service.telemetry.report = lost_response
        self.assertEqual(run(config,root/'state')['state'],'retry_pending')
        pending = json.loads((root/'state'/'state.json').read_text())['pending']['sample_id']
        self.app.service.telemetry.report = original
        self.assertTrue(run(config,root/'state')['duplicate'])
        with self.app.service.session() as c:
            self.assertEqual(c.execute('SELECT sample_id FROM usage_samples').fetchall()[0][0], pending)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM usage_samples').fetchone()[0], 1)
        status = self.request('GET','/api/status',token=self.admin)[1]['nodes'][0]['usage_status']
        self.assertEqual(status['remaining_pct'],60)
        config.chmod(0o644)
        with self.assertRaises(ValueError):run(config,root/'different-state')

class UpgradeTests(HTTPCase):
    def test_upgrade_preserves_active_execution_and_queue(self):
        from app.storage import initialize
        worker = self.node()
        active = self.task(worker['account'])
        queued = self.task(worker['account'])
        _, claim = self.claim(active, worker['exec_token'])
        with self.app.service.session() as c:
            before = {name:list(map(tuple,c.execute('SELECT * FROM '+name))) for name in ('tasks','executions','nodes','events','task_contracts')}
        # 在隔离库重新执行增量初始化，所有现有业务行不变。
        c=self.app.db()
        initialize(c)
        c.close()
        with self.app.service.session() as c:
            after = {name:list(map(tuple,c.execute('SELECT * FROM '+name))) for name in before}
        self.assertEqual(before,after)
        self.assertEqual(self.claim(active,worker['exec_token'])[1]['attempt_id'],claim['attempt_id'])
        self.assertEqual(self.finish(active,worker['exec_token'])[0],200)
        self.assertEqual(self.task_state(queued)['status'],'queued')
