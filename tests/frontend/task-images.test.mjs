import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
const url = (s) => `data:text/javascript;base64,${Buffer.from(s).toString('base64')}`;
const ui = url(await readFile(new URL('../../app/static/ui.js', import.meta.url), 'utf8'));
const api = url(await readFile(new URL('../../app/static/api.js', import.meta.url), 'utf8'));
const source = (await readFile(new URL('../../app/static/task-images.js', import.meta.url), 'utf8'))
  .replace("'./ui.js'", JSON.stringify(ui)).replace("'./api.js'", JSON.stringify(api));
const { imagePayload } = await import(url(source));
test('生图表单固定人工验收并传递单次授权和图片规格', () => {
  const form = new Map(Object.entries({
    criteria: '蓝色方形', assignee: 'node@example.invalid', generation_authorized: 'on',
    image_prompt: '完整提示', image_ratio: '1:1', image_count: '2', review_policy: 'rules',
  }));
  const result = imagePayload(form);
  assert.equal(result.review_policy, 'manual');
  assert.equal(result.task_type, 'image');
  assert.equal(result.generation_authorized, true);
  assert.equal(result.assignee, 'node@example.invalid');
  assert.equal(result.image.count, 2);
  assert.equal(result.image.prompt, '完整提示');
  form.set('generation_authorized', null);
  assert.equal(imagePayload(form).generation_authorized, false);
  form.set('criteria', '');
  assert.throws(() => imagePayload(form), /验收标准/);
});
