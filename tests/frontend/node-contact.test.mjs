import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

// data URL 保持与无 package.json 的原生 ES module 应用一致。
const ui = await readFile(new URL('../../app/static/ui.js', import.meta.url), 'utf8');
const uiURL = `data:text/javascript;base64,${Buffer.from(ui).toString('base64')}`;
const source = (await readFile(new URL('../../app/static/node-contact.js', import.meta.url), 'utf8'))
  .replace("'./ui.js'", JSON.stringify(uiURL));
const { contactStatus } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);

test('只有近期有效轮询呈现联系成功，未收到与超时不伪装成离线', () => {
  assert.equal(contactStatus({ state: 'recent' }).label, '最近有联系');
  assert.equal(contactStatus({ state: 'recent' }).tone, 'success');
  assert.equal(contactStatus({ state: 'never' }).label, '尚未收到轮询');
  assert.equal(contactStatus({ state: 'stale' }).label, '联系待确认');
  assert.equal(contactStatus({ state: 'unavailable' }).label, '观测暂不可用');
  assert.equal(contactStatus().label, '联系状态未知');
});

test('刷新失败覆盖缓存中的成功状态，保留证据而不声称当前在线', () => {
  assert.equal(contactStatus({ state: 'recent' }, true).label, '状态待刷新');
  assert.equal(contactStatus({ state: 'recent' }, true).tone, 'warning');
});
