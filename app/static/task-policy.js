import { h, field } from './ui.js';
import { mountImageFields, updateImageFields, imagePayload } from './task-images.js';

export function mountPolicy(container, role) {
  if (container.dataset.role === role && container.childElementCount) { updatePolicy(); return; }
  container.dataset.role = role;
  mountImageFields(document.getElementById('task-image-fields'), role);
  container.replaceChildren(
    field('验收方式', h('select', { id: 'review-policy', name: 'review_policy' },
      h('option', { value: 'manual' }, '人工验收'),
      h('option', { value: 'assisted', disabled: role !== 'publisher' }, 'AI 辅助，人工决定（需发布者身份）'),
      h('option', { value: 'rules' }, '规则自动验收：JSON 记录排序'))),
    h('div', { id: 'manual-criteria' }, field('冻结的验收标准', h('textarea', {
      id: 'review-criteria', name: 'criteria', rows: 3, maxlength: 10000,
      placeholder: '逐条写明需要核对的标准；发布后固定为版本 1。' }))),
    h('div', { id: 'sort-contract', hidden: true },
      h('p', { class: 'warning-copy' }, '仅用于完整保留记录的排序。任务要求由固定契约生成，不允许附加摘要、真实性等语义要求。'),
      field('输入记录（JSON 数组，最多 256 条）', h('textarea', { id: 'sort-records', name: 'records', rows: 5,
        placeholder: '[{"id":2,"name":"乙"},{"id":1,"name":"甲"}]' })),
      h('div', { class: 'form-columns' },
        field('排序字段', h('input', { id: 'sort-key', name: 'sort_key', value: 'id', maxlength: 128 })),
        field('排序方向', h('select', { id: 'sort-direction', name: 'direction' },
          h('option', { value: 'asc' }, '升序'), h('option', { value: 'desc' }, '降序')))),
      h('label', { class: 'check-field', for: 'sort-authorized' },
        h('input', { type: 'checkbox', id: 'sort-authorized', name: 'rules_authorized' }),
        '我确认全部要求都能由此契约核验，授权平台自动决定')));
  container.querySelector('#review-policy').addEventListener('change', updatePolicy);
  document.getElementById('task-type').onchange = updatePolicy;
  updatePolicy();
}
function updatePolicy() {
  const image = document.getElementById('task-type').value === 'image';
  const policy = document.getElementById('review-policy');
  if (image) policy.value = 'manual';
  for (const option of policy.options) option.disabled = option.value !== 'manual' &&
    (image || option.value === 'assisted' && document.getElementById('task-policy-fields').dataset.role !== 'publisher');
  updateImageFields(image);
  const rules = document.getElementById('review-policy').value === 'rules';
  document.getElementById('sort-contract').hidden = !rules;
  document.getElementById('manual-criteria').hidden = rules;
  const details = document.getElementById('task-details');
  details.closest('.field').hidden = rules || image;
  details.required = !rules && !image;
  document.getElementById('review-criteria').required = image;
  document.getElementById('sort-records').required = rules;
  document.getElementById('sort-key').required = rules;
  document.getElementById('sort-authorized').required = rules;
}
export function policyPayload(form) {
  if (form.get('task_type') === 'image') return imagePayload(form);
  const policy = form.get('review_policy') || 'manual';
  if (policy !== 'rules') return { review_policy: policy, criteria: form.get('criteria') || '', details: form.get('details') };
  let records;
  try { records = JSON.parse(form.get('records')); } catch { throw new Error('输入记录必须是有效 JSON 数组。'); }
  return { review_policy: policy, rules_authorized: form.get('rules_authorized') === 'on',
    rules: { kind: 'json_sort', records, sort_key: form.get('sort_key'), direction: form.get('direction') } };
}
