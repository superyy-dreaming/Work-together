export function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === 'class') element.className = value;
    else if (['value', 'disabled', 'checked', 'selected', 'readOnly'].includes(name)) element[name] = value;
    else element.setAttribute(name, value === true ? '' : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

export const icon = (name) => h('img', { src: `/static/icons/${name}.svg`, alt: '', width: 16, height: 16 });
export const button = (label, action, attrs = {}, iconName = '') => h('button',
  { type: 'button', class: 'button', 'data-action': action, ...attrs },
  iconName ? icon(iconName) : null, label);
export const statusNames = { queued: '待领取', running: '执行中', pending_acceptance: '待验收', accepted: '已验收', terminated: '已终止' };
export const modeNames = { autonomous: '自主执行', reminder: '提醒模式', unknown: '模式未确认' };
export const accountLabel = (value) => value === '__legacy_global__' ? '旧全局接入（未映射）' : value || '任务池';
export const badge = (status) => h('span', { class: `badge badge-${Object.hasOwn(statusNames, status) ? status : 'unknown'}` }, statusNames[status] || '未知状态');
export function dateText(value, short = false) {
  if (!value) return '未提供';
  const date = new Date(typeof value === 'number' ? value * 1000 : value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('zh-CN', short
    ? { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }
    : { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
}
export function empty(title, description, image = 'checklist', action = null) {
  return h('div', { class: 'empty' }, icon(image), h('h3', {}, title), h('p', {}, description), action);
}
export function heading(title, count, action = null) {
  return h('div', { class: 'section-heading' },
    h('div', { class: 'heading-group' }, h('h2', {}, title), count === null ? null : h('span', { class: 'count' }, count)),
    action);
}
export function taskRows(tasks, title, description) {
  if (!tasks.length) return empty(title, description);
  return tasks.map((task) => h('div', { class: 'task-row' },
    h('span', { class: 'task-symbol' }, icon(task.status === 'pending_acceptance' ? 'check' : 'checklist')),
    h('div', { class: 'task-main' },
      button(task.title || '未命名任务', 'detail', { class: 'task-title', 'data-id': task.id }),
      h('div', { class: 'task-meta' }, h('span', {}, accountLabel(task.assignee)), h('span', {}, dateText(task.updated, true)))),
    badge(task.status),
    button(h('span', { class: 'action-label' }, task.status === 'pending_acceptance' ? '查看结果' : '查看'), 'detail',
      { class: 'text-button row-action', 'data-id': task.id, 'aria-label': `查看任务：${task.title}` }, 'chevron-right')));
}
export const eventNames = {
  task_created: '发布了任务', task_claimed: '领取了任务', task_submitted: '提交了结果',
  task_accepted: '验收通过', task_terminated: '终止了任务', node_deleted: '删除了账号', node_created: '接入了账号', node_paused: '暂停接单',
  node_resumed: '恢复接单', credentials_rotated: '轮换了接入凭据',
  legacy_identity_linked: '关联了旧入口身份', legacy_migration_verified: '验证了独立接入', legacy_retired: '退役了旧入口',
  dispatch_frozen: '暂停了新派发', dispatch_resumed: '恢复了新派发',
  image_authorized: '确认了本次生图授权', image_uploaded: '上传了图片产物',
};
export function activity(events) {
  if (!events.length) return h('p', { class: 'side-caption' }, '新操作会记录在这里。历史操作不补造记录。');
  return h('ol', { class: 'activity' }, events.map((event) =>
    h('li', {}, h('p', {}, eventNames[event.kind] || event.kind,
      event.title || event.account ? ` · ${event.title || accountLabel(event.account)}` : ''),
    h('time', {}, dateText(event.created, true)))));
}
export function field(label, input, help = '') {
  const target = input.matches('input,select,textarea') ? input : input.querySelector('input,select,textarea');
  if (help && target) target.setAttribute('aria-describedby', `${target.id}-help`);
  return h('div', { class: 'field' }, h('label', { for: target?.id }, label), input,
    help ? h('p', { class: 'field-help', id: `${target?.id}-help` }, help) : null);
}
