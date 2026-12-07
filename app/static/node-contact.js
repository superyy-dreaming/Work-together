import { h, button, dateText } from './ui.js';

export function contactStatus(contact, stale = false) {
  if (stale) return { label: '状态待刷新', tone: 'warning', help: '管理数据刷新失败，请重试。下方保留上次收到的证据。' };
  const states = {
    recent: { label: '最近有联系', tone: 'success', help: '最近 3 分钟收到有效轮询，说明该轮询地址可达。' },
    stale: { label: '联系待确认', tone: 'warning', help: '最近 3 分钟未收到轮询。请检查 Muse 中的轮询任务和授权，不能据此判断离线。' },
    never: { label: '尚未收到轮询', tone: 'neutral', help: '尚未记录到当前配置的轮询。请将配置交给对应 Muse，并让它发起轮询。' },
    unavailable: { label: '观测暂不可用', tone: 'warning', help: '轮询记录暂不可用。请稍后刷新或联系运维核对，任务状态不受此判断影响。' },
  };
  return states[contact?.state] || { label: '联系状态未知', tone: 'neutral', help: '暂无可用的轮询观测，请刷新后核对。' };
}

export function contactBadge(contact, stale = false) {
  const status = contactStatus(contact, stale);
  return h('span', { class: `badge contact-${status.tone}` }, status.label);
}

export function contactTime(value) {
  if (!value) return '尚无记录';
  return new Date(value * 1000).toLocaleString('zh-CN', { hour12: false });
}

export function connectionEvidence(node, stale = false) {
  const status = contactStatus(node.contact, stale);
  const evidence = node.execution_evidence || {};
  const claim = evidence.last_claim;
  const completed = evidence.last_completed;
  return h('section', { class: 'connection-evidence', 'aria-label': 'Muse 接入状态' },
    h('div', { class: 'section-heading' }, h('h3', {}, 'Muse 接入状态'), contactBadge(node.contact, stale)),
    h('p', { class: 'side-caption' }, status.help),
    h('dl', { class: 'connection-facts' },
      h('dt', {}, node.credential_version ? `当前配置 · v${node.credential_version}` : '旧全局入口'),
      h('dd', {}, node.credential_version ? '已创建' : '单独记录轮询来源'),
      h('dt', {}, '最近轮询'), h('dd', {}, contactTime(node.contact?.last_poll_at)),
      h('dt', {}, '已记录轮询'), h('dd', {}, `${node.contact?.poll_count ?? 0} 次（不代表持续在线）`),
      h('dt', {}, '最近领取'), h('dd', {}, claim ? dateText(claim.claimed) : '尚无领取记录'),
      h('dt', {}, '最近回传'), h('dd', {}, completed ? dateText(completed.finished) : '尚无回传记录'),
      h('dt', {}, '该回传的验收'), h('dd', {}, completed?.accepted_at ? dateText(completed.accepted_at)
        : completed ? '待人工验收' : '尚无回传可验收')),
    completed || claim ? button('查看任务证据', 'detail',
      { class: 'text-button', 'data-id': (completed || claim).task_id }, 'arrow-right') : null,
    h('p', { class: 'field-help' }, '轮询只证明请求到达，手动测试也会计入。领取与回传是账号历史记录，不证明当前凭据、Muse 自主执行或零批准卡已验证。'));
}

export function legacyEvidence(model, stale = false) {
  const legacy = model.legacy_connection;
  if (!legacy) return null;
  return h('details', { class: 'legacy-evidence' },
    h('summary', {}, '旧全局入口', legacy.mapped ? ` · 已映射到 ${legacy.account}` : ' · 归属待核对',
      contactBadge(legacy.contact, stale)),
    connectionEvidence(legacy, stale));
}
