import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const source = await readFile(new URL('../../app/static/connection-config.js', import.meta.url), 'utf8');
const { connectionConfig, writeClipboard } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
const credentials = Object.freeze({
  account: '测试 "A" 账号@example.invalid',
  poll_url: '/poll/test-handle',
  poll_handle: 'test-handle',
  exec_token: 'test-node-token',
  credential_version: 3,
  step1: '核对归属。\n仅测试任务。',
  step2: '先验证提醒模式。',
  install_instruction: '核对归属。\n仅测试任务。\n\n先验证提醒模式。',
});
const node = Object.freeze({ account: credentials.account, mode: 'reminder', accept_on: 0 });

test('完整配置保留原字段和暂停状态，派生地址使用当前平台', () => {
  for (const origin of ['http://127.0.0.1:18180', 'https://team.example.invalid']) {
    const result = JSON.parse(connectionConfig(credentials, node, origin));
    for (const [key, value] of Object.entries(credentials)) {
      assert.equal(result[key], key === 'poll_url' ? origin + value : value);
    }
    assert.equal(result.platform_url, origin);
    assert.equal(result.claim_url, origin + '/api/tasks/claim');
    assert.equal(result.finish_url, origin + '/api/tasks/finish');
    assert.equal(result.usage_url, origin + '/api/usage');
    assert.equal(result.mode, 'reminder');
    assert.equal(result.accept_on, 0);
    assert.equal(Object.keys(result).length, 14);
  }
});

test('拒绝跨账号、缺失字段与外站轮询地址', () => {
  assert.throws(() => connectionConfig(credentials, { ...node, account: 'other' }, 'https://team.example.invalid'), /账号配置/);
  assert.throws(() => connectionConfig(null, node, 'https://team.example.invalid'), /账号配置/);
  assert.throws(() => connectionConfig({ ...credentials, exec_token: '' }, node, 'https://team.example.invalid'), /不完整/);
  assert.throws(() => connectionConfig({ ...credentials, poll_url: 'https://elsewhere.example/poll/x' }, node, 'https://team.example.invalid'), /不一致/);
});

test('仅复制当前节点字段，不包含会话令牌或其他节点', () => {
  const result = JSON.parse(connectionConfig({ ...credentials, admin_token: 'session-secret', other_nodes: ['other'] }, node, 'https://team.example.invalid'));
  assert.equal(result.admin_token, undefined);
  assert.equal(result.other_nodes, undefined);
  assert.equal(result.exec_token, credentials.exec_token);
});

test('自主配置包含独立验证协议，明确资格尚未通过', () => {
  const verification = { poll_url: '/api/verification/poll', note: '后台触发待验证' };
  const result = JSON.parse(connectionConfig({ ...credentials, verification },
    { ...node, mode: 'autonomous', autonomy: { state: 'unverified', requested_mode: 'autonomous' } },
    'https://team.example.invalid'));
  assert.equal(result.verification.qualification, 'unverified');
  assert.equal(result.verification.poll_url, '/api/verification/poll');
  assert.equal(result.verification.requested_mode, 'autonomous');
});

test('可选生图配置保留旧轮询，新增地址绑定当前平台', () => {
  const result = JSON.parse(connectionConfig({ ...credentials, image_generation: {
    poll_url: 'https://other.invalid/', note: '需适配和单次授权',
  } }, node, 'https://team.example.invalid'));
  assert.equal(result.poll_url, 'https://team.example.invalid/poll/test-handle');
  assert.equal(result.image_generation.poll_url, result.poll_url + '?image_protocol=1');
  assert.equal(result.image_generation.upload_url, 'https://team.example.invalid/api/tasks/images');
  assert.equal(result.image_generation.protocol, 1);
});

test('等待剪贴板确认后成功，拒绝或不支持时提供明确错误', async () => {
  let completed = false;
  let release;
  const text = connectionConfig(credentials, node, 'https://team.example.invalid');
  const writing = writeClipboard(text, { writeText(value) {
    assert.equal(value, text);
    return new Promise((resolve) => { release = resolve; });
  } }).then(() => { completed = true; });
  assert.equal(completed, false);
  release();
  await writing;
  assert.equal(completed, true);
  await assert.rejects(writeClipboard(text, { writeText() { throw new Error('denied'); } }), /复制未完成/);
  await assert.rejects(writeClipboard(text, {}), /不支持直接复制/);
  await assert.rejects(writeClipboard('', {}), /没有可复制/);
});
