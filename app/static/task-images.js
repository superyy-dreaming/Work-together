import { h, field } from './ui.js';
import { imageBlob } from './api.js';

export function mountImageFields(container, role) {
  container.replaceChildren(
    field('画面要求 / 提示词', h('textarea', { id: 'image-prompt', name: 'image_prompt', rows: 4, maxlength: 10000,
      placeholder: '描述主体、场景、风格、构图，以及需要出现的准确文字。' }),
    '首版仅支持文字生图，不支持参考图或外链。'),
    h('div', { class: 'form-columns' },
      field('画面比例', h('select', { id: 'image-ratio', name: 'image_ratio' },
        ['1:1', '4:3', '3:4', '16:9', '9:16'].map((ratio) => h('option', { value: ratio }, ratio)))),
      field('生成张数', h('select', { id: 'image-count', name: 'image_count' },
        [1, 2, 3, 4].map((count) => h('option', { value: count }, `${count} 张`))))),
    field('避免出现（可选）', h('input', { id: 'image-negative', name: 'image_negative', maxlength: 2000,
      placeholder: '例如：水印、错误文字、额外人物' })),
    ...(role === 'publisher' ? [field('指定生图账号', h('input', { id: 'image-assignee', name: 'image_assignee', maxlength: 128 }),
      '填写已接入平台且已确认本次授权的完整账号。')] : []),
    h('p', { class: 'field-help' }, '回传 8 位 RGB/RGBA 非交错 PNG，每张不超过 4 MiB、每边 64–4096px。生图仅支持人工验收，执行端需先适配图片协议 v1。'),
    h('label', { class: 'check-field', for: 'image-authorized' },
      h('input', { type: 'checkbox', id: 'image-authorized', name: 'generation_authorized' }),
      '我已向指定账号负责人确认本次生图授权与可用额度。遇额外批准或付款要求时停止，不绕过授权。'));
}

export function updateImageFields(image) {
  document.getElementById('task-image-fields').hidden = !image;
  document.getElementById('image-prompt').required = image;
  document.getElementById('image-authorized').required = image;
  const publisherAccount = document.getElementById('image-assignee');
  if (publisherAccount) publisherAccount.required = image;
  const assignee = document.getElementById('task-assignee');
  assignee.closest('.field').hidden = image && Boolean(publisherAccount);
  assignee.required = image && !publisherAccount;
  document.getElementById('task-title').placeholder = image ? '例如：生成新品介绍的方形配图' : '例如：整理产品周会纪要';
  document.getElementById('task-submit').textContent = image ? '发布生图任务' : '发布到任务池';
}

export function imagePayload(form) {
  if (!form.get('criteria')?.trim()) throw new Error('请填写图片验收标准，例如画面内容、文字与风格要求。');
  return { task_type: 'image', review_policy: 'manual', criteria: form.get('criteria'),
    assignee: form.get('image_assignee') || form.get('assignee'),
    generation_authorized: form.get('generation_authorized') === 'on',
    image: { prompt: form.get('image_prompt'), negative_prompt: form.get('image_negative') || '',
      aspect_ratio: form.get('image_ratio'), count: Number(form.get('image_count')) } };
}

export function imageSection(data, state) {
  if (!data.image) return null;
  const { image, artifacts, task } = data;
  return h('section', { class: 'detail-section' }, h('h3', {}, `图片产物 · ${artifacts.length}/${image.count} 张`),
    h('p', { class: 'field-help' }, `${image.aspect_ratio} · PNG · 单次人工授权，不代表生图自主资格已验证`),
    image.authorization_current === false && task.status === 'queued' ? h('p', { class: 'warning-copy' },
      '账号凭据已轮换，本任务的生图授权已过期，不会继续派发。请与负责人重新核对后发布新任务，保留此记录。') : null,
    !artifacts.length ? h('p', { class: 'muted' }, '等待指定账号通过图片协议回传。旧版文本 hook 不会领取此任务。') : null,
    task.status === 'running' && artifacts.length ? h('p', { class: 'warning-copy' }, '图片已上传，执行端尚未提交完成，暂不可验收。') : null,
    h('div', { class: 'image-gallery' }, artifacts.map((item) => h('figure', { class: 'image-artifact', 'data-image': item.id },
      h('div', { class: 'image-preview' }, h('p', { class: 'image-state', role: 'status' }, '正在加载图片…')),
      h('figcaption', {}, h('strong', {}, `图片 ${item.slot}`), h('p', {}, item.alt),
        h('p', { class: 'field-help' }, `${item.width} × ${item.height}px · ${(item.size / 1024).toFixed(0)} KiB`),
        h('div', { class: 'image-actions' })),
      task.status === 'pending_acceptance' ? h('label', { class: 'check-field', for: `review-image-${item.id}` },
        h('input', { type: 'checkbox', id: `review-image-${item.id}`, 'data-review-image': item.id,
          checked: state.reviewedImages?.has(item.id) }), '已核对这张图片符合验收要求') : null))));
}

let currentTask = null;
const cache = new Map();
let controller = new AbortController();
export function clearImages() {
  currentTask = null;
  controller.abort();
  controller = new AbortController();
  for (const item of cache.values()) if (item.url) URL.revokeObjectURL(item.url);
  cache.clear();
}
export function hydrateImages(data) {
  const taskId = data?.task.id ?? null;
  if (taskId !== currentTask) { clearImages(); currentTask = taskId; }
  for (const item of data?.artifacts || []) {
    const figure = document.querySelector(`[data-image="${item.id}"]`);
    if (!figure) continue;
    const preview = figure.querySelector('.image-preview');
    let entry = cache.get(item.id);
    if (!entry) {
      entry = { url: null };
      const signal = controller.signal;
      entry.promise = imageBlob(item.id, signal).then((blob) => {
        if (signal.aborted) throw new Error('图片加载已取消');
        entry.url = URL.createObjectURL(blob);
        return entry.url;
      });
      cache.set(item.id, entry);
    }
    entry.promise.then((url) => {
      if (!figure.isConnected || currentTask !== taskId) return;
      const image = h('img', { src: url, alt: item.alt, width: item.width, height: item.height, decoding: 'async' });
      image.addEventListener('error', () => {
        preview.replaceChildren(h('p', { class: 'field-error' }, '浏览器无法显示图片，请下载核对，不要直接验收。'));
      });
      preview.replaceChildren(image);
      figure.querySelector('.image-actions').replaceChildren(
        h('a', { class: 'button', href: url, target: '_blank', rel: 'noopener' }, '查看原图'),
        h('a', { class: 'button', href: url, download: `${taskId}-${item.slot}.png` }, '下载 PNG'));
    }).catch((error) => {
      if (!figure.isConnected || currentTask !== taskId) return;
      cache.delete(item.id);
      const retry = h('button', { type: 'button', class: 'button' }, '重新加载');
      retry.addEventListener('click', () => { retry.disabled = true; hydrateImages(data); });
      preview.replaceChildren(h('p', { class: 'field-error' }, error.message), retry);
    });
  }
}
