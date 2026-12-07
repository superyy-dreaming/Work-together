import { executionCell, usageCell } from './account-status.js';
import { h, icon, button, badge, heading, taskRows, empty, activity, field, accountLabel, dateText, modeNames, statusNames } from './ui.js';
import { imageSection } from './task-images.js';
import { autonomyPanel, publisherPanel, reviewPanel, qualificationBadge, workerStatus } from './governance.js';
import { contactBadge, contactTime, connectionEvidence, legacyEvidence } from './node-contact.js';

function metric(label, value, iconName, suffix) {
  return h('div', { class: 'metric' }, h('div', { class: 'metric-label' }, icon(iconName), label),
    h('div', { class: 'metric-value' }, h('strong', { class: typeof value === 'number' ? '' : 'metric-unknown' }, value), h('span', {}, suffix)));
}
export function disconnected() {
  return h('div', {},
    h('div', { class: 'summary', 'aria-label': '尚未连接的统计' },
      metric('待领取', '未连接', 'checklist', ''), metric('执行中', '未连接', 'clock', ''),
      metric('待验收', '未连接', 'check', ''), metric('接入账号', '未连接', 'people', '')),
    h('section', { class: 'surface empty welcome' }, icon('link'),
      h('h2', {}, '连接后，团队任务尽在眼前'),
      h('p', {}, '查看任务进展、验收产物，或为团队接入新的执行账号。'),
      button('连接工作空间', 'connect', { class: 'button button-primary' }, 'link'),
      h('div', { class: 'welcome-steps' },
        h('span', {}, icon('checklist'), '发布与追踪任务'),
        h('span', {}, icon('people'), '管理执行账号'),
        h('span', {}, icon('check'), '核对并验收结果'))));
}
export function overview(model, stale = false) {
  const active = model.nodes.filter((node) => node.accept_on).length;
  const summary = h('div', { class: 'summary', 'aria-label': '全部任务统计' },
    metric('待领取', model.summary.queued, 'checklist', '项任务'),
    metric('执行中', model.summary.running, 'clock', '项任务'),
    metric('待验收', model.summary.pending_acceptance, 'check', '项结果'),
    metric('接入账号', model.nodes.length, 'people', `${active} 个开启接单`));
  const attention = model.summary.needs_review ? h('div', { class: 'attention' }, icon('alert'),
    h('div', { class: 'attention-copy' }, h('strong', {}, `${model.summary.needs_review} 项历史执行需要核对`),
      h('p', {}, '缺少可追溯的执行记录，不能据此判定失败或重新派发。')),
    button('查看执行中任务', 'filter', { class: 'text-button', 'data-status': 'running' }, 'arrow-right')) : null;
  const section = (title, status, noTitle, noDescription) => h('section', {},
    heading(title, model.summary[status], button('查看全部', 'filter', { class: 'text-button', 'data-status': status }, 'arrow-right')),
    h('div', { class: 'surface' }, taskRows(model.focus[status], noTitle, noDescription)));
  const accounts = h('section', {},
    heading('执行账号', null, button('管理', 'view', { class: 'text-button', 'data-view': 'accounts' }, 'arrow-right')),
    h('div', { class: 'surface' }, model.nodes.length ? model.nodes.slice(0, 5).map((node) =>
      h('div', { class: 'account-compact' }, h('span', { class: 'avatar' }, node.account.slice(0, 1)),
        h('div', { class: 'account-info' }, h('div', { class: 'account-name' }, node.account),
          h('p', { class: 'muted' }, modeNames[node.mode] || '模式未确认')),
        h('div', { class: 'account-connection' }, contactBadge(node.contact, stale),
          h('span', { class: 'account-availability' }, !node.accept_on ? '接单暂停' : node.running_count ? '执行中' : node.untracked_count ? '执行待核对' : '接单开启'))))
      : empty('还没有执行账号', '在接入与设置中添加账号。', 'people')),
    h('p', { class: 'side-caption' }, '接单开启不代表 Muse 已连上。联系状态根据最近轮询判断。'),
    legacyEvidence(model, stale));
  return h('div', {}, summary, workerStatus(model.review_worker), attention,
    h('div', { class: 'overview-grid' },
      h('div', { class: 'overview-main' },
        section('等待你验收', 'pending_acceptance', '暂无待验收结果', '账号提交结果后，你可以在这里核对产物。'),
        section('正在进行', 'running', '当前没有执行中的任务', '已领取的任务会显示在这里。'),
        section('待领取队列', 'queued', '队列已处理完毕', '发布新的任务，让可用账号继续协作。')),
      h('aside', { class: 'overview-side' }, accounts,
        h('section', {}, heading('最近动态', null), activity(model.events)))));
}

function taskTable(data, selectedId) {
  if (!data.tasks.length) return h('div', { class: 'surface' }, empty('没有找到匹配的任务', '试试调整搜索词或清除筛选条件。'));
  return h('div', { class: 'surface' }, h('table', { class: 'table', 'aria-label': '任务列表' },
    h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, '任务'), h('th', { scope: 'col' }, '状态'),
      h('th', { scope: 'col', class: 'optional-column' }, '指定账号'), h('th', { scope: 'col', class: 'optional-column' }, '更新时间'), h('th', { scope: 'col' }, '操作'))),
    h('tbody', {}, data.tasks.map((task) => h('tr', { class: selectedId === task.id ? 'selected' : '' },
      h('td', {}, button(task.title || '未命名任务', 'detail', { class: 'task-title', 'data-id': task.id }),
        task.task_type === 'image' ? h('span', { class: 'badge badge-unknown' }, '生图') : null,
        task.needs_review ? h('div', { class: 'small' }, '历史执行待核对') : null),
      h('td', {}, badge(task.status)),
      h('td', { class: 'optional-column' }, accountLabel(task.assignee)),
      h('td', { class: 'optional-column' }, dateText(task.updated, true)),
      h('td', {}, (task.status === 'queued' || task.status === 'running')
        ? button('终止', 'terminate', { class: 'button button-small button-danger-outline', 'data-id': task.id, 'data-title': task.title || '' })
        : null))))));
}
export function detail(data, busy, state) {
  if (!data) return null;
  const task = data.task;
  const entries = [['指定账号', accountLabel(task.assignee)], ['实际执行', task.canonical_executor ? `${accountLabel(task.canonical_executor)}${task.canonical_executor !== task.executor ? '（历史旧入口）' : ''}` : task.executor ? accountLabel(task.executor) : '尚无执行记录'],
    ['发布时间', dateText(task.created)], ['最后更新', dateText(task.updated)], ['任务 ID', task.id]];
  const terminateAction = (task.status === 'queued' || task.status === 'running') ? h('div', { class: 'detail-actions' },
    button(busy.has(`terminate:${task.id}`) ? '正在终止…' : '终止任务', 'terminate',
      { class: 'button button-danger-outline', 'data-id': task.id, 'data-title': task.title || '', disabled: busy.has(`terminate:${task.id}`) }),
    h('p', { class: 'field-help' }, '终止后任务立即停止派发或执行，执行端再回传会被拒绝。此操作不可恢复。')) : null;
  return h('aside', { class: 'detail-pane', 'aria-label': '任务详情' },
    h('div', { class: 'detail-heading' }, button('返回列表', 'close-detail', { class: 'text-button' }, 'arrow-left'),
      h('span', { class: 'muted' }, '任务详情')),
    h('div', { class: 'detail-body' }, badge(task.status), h('h2', { id: 'detail-title', tabindex: '-1' }, task.title),
      h('dl', { class: 'detail-meta' }, entries.map(([term, definition]) => [h('dt', {}, term), h('dd', {}, definition)])),
      task.needs_review ? h('p', { class: 'warning-copy' }, '该任务来自旧版本，没有领取归属证据。请先核对执行端状态，平台不会自动重派。') : null,
      h('section', { class: 'detail-section' }, h('h3', {}, '任务要求'), h('div', { class: 'prose' }, task.details || '未填写任务要求')),
      imageSection(data, state),
      h('section', { class: 'detail-section' }, h('h3', {}, '执行结果'),
        h('div', { class: 'prose' }, task.result || (task.status === 'queued' ? '等待账号领取并执行。' : '尚未回传结果。'))),
      reviewPanel(data.review, task, state),
      h('section', { class: 'detail-section' }, h('h3', {}, '执行记录'),
        data.executions.map((execution) => h('p', { class: 'side-caption' }, `第 ${execution.epoch} 次执行 · ${accountLabel(execution.executor)} · ${dateText(execution.claimed, true)}`)),
        activity(data.events))),
    task.status === 'pending_acceptance' ? h('div', { class: 'detail-actions' },
      button(busy.has(`accept:${task.id}`) ? '正在验收…' : '验收通过', 'accept',
        { class: 'button button-primary', 'data-id': task.id, disabled: busy.has(`accept:${task.id}`) ||
          Boolean(data.image && !data.artifacts.every((item) => state.reviewedImages?.has(item.id))) }, 'check'),
      h('p', { class: 'field-help' }, '请先核对上方产物是否满足任务要求。')) : null,
    terminateAction);
}
export function tasks(state) {
  const filters = state.filters;
  const search = h('form', { id: 'search-form', class: 'filter-bar' },
    h('div', { class: 'search-field' }, h('label', { for: 'task-search' }, '搜索任务标题'), icon('search'),
      h('input', { id: 'task-search', name: 'q', type: 'search', value: filters.draft, placeholder: '搜索任务标题', maxlength: 160 })),
    h('div', { class: 'filter-field' }, h('label', { for: 'status-filter' }, '任务状态'),
    h('select', { id: 'status-filter', name: 'status', 'aria-label': '任务状态' },
      h('option', { value: '' }, '全部状态'), Object.entries(statusNames).map(([value, label]) => h('option', { value, selected: filters.status === value }, label)))),
    h('div', { class: 'filter-field' }, h('label', { for: 'account-filter' }, '指定账号'),
    h('select', { id: 'account-filter', name: 'assignee', 'aria-label': '指定账号' },
      h('option', { value: '' }, '全部账号'), state.model.nodes.map((node) => h('option', { value: node.account, selected: filters.assignee === node.account }, node.account)))),
    h('button', { id: 'filter-submit', class: 'button', type: 'submit' }, '筛选'));
  const data = state.taskData;
  const pagination = data ? h('div', { class: 'pagination' }, h('span', {}, `共 ${data.total} 项任务`,
    filters.q || filters.status || filters.assignee ? ' · 已筛选' : ''),
    h('div', { class: 'pagination-controls' },
      button('清除筛选', 'clear-filters', { class: 'text-button', disabled: !filters.q && !filters.status && !filters.assignee }),
      button('上一页', 'page', { class: 'button button-small', 'data-delta': '-1', disabled: data.page <= 1 || state.listLoading }),
      h('span', {}, `${data.page} / ${Math.max(1, Math.ceil(data.total / data.limit))}`),
      button('下一页', 'page', { class: 'button button-small', 'data-delta': '1', disabled: data.page * data.limit >= data.total || state.listLoading }))) : null;
  return h('div', { class: `workspace${state.detail ? ' has-detail' : ''}` },
    h('div', { class: 'task-list-pane', 'aria-busy': state.listLoading ? 'true' : 'false' }, search,
      state.listLoading ? h('p', { class: 'side-caption' }, '正在更新任务列表…') : null,
      data ? taskTable(data, state.detail?.task.id) : h('div', { class: 'surface' }, empty('正在读取任务', '稍后将显示任务列表。')),
      pagination),
    detail(state.detail, state.busy, state));
}

function verifyButton(node, busy) {
  const a = node.autonomy;
  if (!a) return null;
  const detail = button('详情', 'verify-detail', { class: 'text-button', 'data-account': node.account });
  if (a.state === 'verified') return detail;
  if (!a.id) return button('开始验证', 'verify-start', { class: 'button button-small', 'data-account': node.account, disabled: busy.has(`verify-start:${node.account}`) });
  const total = (a.trials || []).length;
  const passed = (a.trials || []).filter((t) => t.passed).length;
  const ready = total > 0 && passed === total;
  return [button(ready ? '一键通过验证' : `验证中 ${passed}/${total}`, 'verify-complete',
    { class: 'button button-small', 'data-account': node.account, disabled: !ready || busy.has(`verify-complete:${node.account}`) }), detail];
}

export function accounts(model, busy, stale = false) {
  if (!model.nodes.length) return h('div', {},
    h('div', { class: 'surface' }, empty('还没有接入账号', '先接入一个提醒模式账号，完成授权与联调。', 'people',
      button('接入账号', 'view', { 'data-view': 'settings', class: 'button button-primary' }))),
    legacyEvidence(model, stale));
  return h('section', {},
    model.dispatch_control?.frozen ? h('p', { class: 'warning-copy', role: 'status' }, '正在维护接入：暂停新派发，原排队任务保留，已领取任务可继续回传。') : null,
    h('p', { class: 'connection-guide' }, '先看 Muse 联系，再看任务证据。接单开关只决定是否允许领取新任务。',
      h('span', { class: 'usage-caption' }, `以下状态截至 ${contactTime(model.updated_at)}；最近有联系表示 3 分钟内收到有效轮询。`)),
    h('div', { class: 'surface' }, h('table', { class: 'table account-table', 'aria-label': '执行账号与用量' },
      h('thead', {}, h('tr', {}, ['账号', 'Muse 联系', '接单状态', '平台执行占用', '剩余用量', '操作'].map((title) =>
        h('th', { scope: 'col' }, title)))),
      h('tbody', {}, model.nodes.map((node) => {
        return h('tr', {},
          h('td', {}, h('div', { class: 'account-name' }, node.account), h('div', { class: 'small' }, modeNames[node.mode] || '模式未确认'), qualificationBadge(node.autonomy)),
          h('td', { 'data-label': 'Muse 联系' }, contactBadge(node.contact, stale),
            h('span', { class: 'usage-caption' }, `最近轮询：${contactTime(node.contact?.last_poll_at)}`),
            button('查看接入状态', 'connection', { class: 'text-button', 'data-account': node.account,
              'aria-label': `查看 ${node.account} 的接入状态` })),
          h('td', { 'data-label': '接单' }, h('span', { class: 'badge' }, node.accept_on ? '接单开启' : '已暂停')),
          h('td', { 'data-label': '平台执行占用' }, executionCell(node, stale)),
          h('td', { 'data-label': '剩余用量' }, usageCell(node.usage_status, stale)),
          h('td', {}, h('span', { class: 'account-actions' }, button(busy.has(`toggle:${node.account}`) ? '正在更新…' : node.accept_on ? '暂停接单' : '恢复接单', 'toggle',
            { class: 'button button-small', 'data-account': node.account, 'data-enabled': node.accept_on ? '0' : '1', disabled: busy.has(`toggle:${node.account}`) }),
            button('删除', 'delete-node', { class: 'button button-small button-danger-outline', 'data-account': node.account, disabled: busy.has(`delete:${node.account}`) }), verifyButton(node, busy))));
      })))),
    h('p', { class: 'side-caption' }, '用量以最近采样为准；周期额度与附加额度不合并。采集不占执行槽，未知不按零计算。暂停仅阻止新领取。'),
    legacyEvidence(model, stale));
}

export function settings(state) {
  if (state.model.role === 'publisher') return publisherPanel(state);
  const create = h('section', { class: 'surface panel-body' }, h('h2', {}, '接入一个执行账号'),
    h('p', { class: 'muted' }, '先验证授权与领取回传，再开启自主执行。'),
    h('form', { id: 'node-form' },
      field('账号名称', h('input', { id: 'node-account', name: 'account', maxlength: 128, required: true, value: state.nodeDraft.account, placeholder: '例如：team@example.com' })),
      field('执行模式', h('select', { id: 'node-mode', name: 'mode' },
        h('option', { value: 'reminder', selected: state.nodeDraft.mode === 'reminder' }, '提醒模式'),
        h('option', { value: 'autonomous', selected: state.nodeDraft.mode === 'autonomous' }, '申请自主执行（待验证）')),
      '申请自主后需通过独立验证才能领取生产任务；不会安装 hook 或改变 Muse 授权。'),
      state.nodeError ? h('p', { class: 'field-error', role: 'alert' }, state.nodeError) : null,
      h('button', { type: 'submit', class: 'button button-primary', disabled: state.busy.has('node-create') },
        icon('plus'), state.busy.has('node-create') ? '正在接入…' : '创建接入配置')),
    h('ol', { class: 'instruction-list' }, h('li', {}, '核对公司账号归属与执行边界。'), h('li', {}, '先完成一次测试任务的领取、回传与验收。'),
      h('li', {}, '自主模式正常运行必须零批准卡、零主人介入。')));
  const credentials = state.credentials;
  const selectedNode = state.model.nodes.find((node) => node.account === state.selectedAccount);
  const copying = Boolean(state.credentialCopy?.pending);
  const copyFeedback = state.credentialCopy;
  const credentialField = (label, name, value) => field(label,
    h('div', { class: 'inline-field', id: `${name}-group` },
      h('input', { id: `${name}-value`, type: state.revealed ? 'text' : 'password', value, readOnly: true, 'aria-label': label, autocomplete: 'off' }),
      button('复制', 'copy', { class: 'button button-small', 'data-field': name,
        disabled: copying, 'aria-label': `复制${label}` }, 'copy')));
  const existing = h('section', { class: 'surface panel-body' }, h('h2', {}, '接入状态与配置'),
    h('p', { class: 'muted' }, '选择账号即可查看 Muse 联系证据。查看配置不会更换凭据。'),
    field('选择账号', h('select', { id: 'credential-account', value: state.selectedAccount },
      h('option', { value: '' }, '请选择执行账号'), state.model.nodes.map((node) => h('option',
        { value: node.account, selected: node.account === state.selectedAccount }, node.account)))),
    selectedNode ? connectionEvidence(selectedNode, state.refreshError) : null,
    h('div', { class: 'connection-refresh' },
      button(state.refreshing ? '正在刷新…' : '刷新接入状态', 'refresh',
        { class: 'button', disabled: state.refreshing }, 'sync'),
      h('span', { class: 'field-help' }, `状态截至 ${contactTime(state.model.updated_at)}`)),
    button(state.busy.has('credentials') ? '正在读取…' : '查看接入配置', 'credentials',
      { class: 'button', disabled: !state.selectedAccount || state.busy.has('credentials') }, 'key'),
    credentials ? h('div', { class: 'credential-box' },
      h('div', { class: 'section-heading' }, h('h3', { class: 'account-name' }, credentials.account),
        button(state.revealed ? '隐藏凭据' : '显示凭据', 'reveal', { class: 'text-button' })),
      h('div', { class: 'configuration-copy' },
        button(copying && copyFeedback.field === 'all' ? '正在复制…' : '复制全部接入配置', 'copy',
          { class: 'button button-primary', 'data-field': 'all', disabled: copying,
            'aria-describedby': 'configuration-copy-help' }, 'copy'),
        h('p', { id: 'configuration-copy-help', class: 'field-help' },
          '一次复制该账号的完整 JSON 配置，含执行模式、接口地址、凭据及接入步骤。请仅粘贴到受信任的账号。'),
        h('p', { id: 'configuration-copy-status',
          class: `copy-feedback${copyFeedback?.error ? ' field-error' : ''}`,
          role: copyFeedback?.error ? 'alert' : 'status', 'aria-atomic': 'true' }, copyFeedback?.message || ''),
        copyFeedback?.error && copyFeedback.text ? h('details', { class: 'manual-copy' },
          h('summary', {}, '展开内容，手动复制'),
          field('待复制内容（含凭据）', h('textarea', { id: 'manual-configuration',
            rows: 8, readOnly: true, spellcheck: 'false', value: copyFeedback.text }))) : null),
      credentialField('轮询地址', 'poll', new URL(credentials.poll_url, location.origin).href),
      credentialField('轮询句柄', 'handle', credentials.poll_handle),
      credentialField('执行令牌', 'token', credentials.exec_token),
      h('p', { class: 'field-help' }, '以上地址属于当前平台。仅在受信任的账号中配置，勿将令牌放进任务正文或日志。'),
      h('div', { class: 'credential-actions' }, h('span', { class: 'muted' }, `凭据版本 ${credentials.credential_version}`),
        button('轮换凭据', 'rotate', { class: 'text-button text-danger' })))
      : h('p', { class: 'side-caption' }, '凭据仅在当前页面显示，离开此页后清除。'));
  return h('div', {},
    h('p', { class: 'connection-guide' }, '如何判断已连上：收到轮询 → 出现领取记录 → 回传结果并验收。',
      h('span', { class: 'usage-caption' }, '配置创建成功和接单开启都不代表已连接。确认自主运行还需在 Muse 侧核实授权及批准卡。'),
      h('span', { class: 'usage-caption' }, `轮询记录自 ${contactTime(state.model.contact_tracking_since)} 启用，不补造此前记录。`)),
    h('div', { class: 'settings-grid' },
      h('div', {}, existing, selectedNode?.migration ? migrationPanel(selectedNode) : null, selectedNode ? h('div', { class: 'surface panel-body governance-container' }, autonomyPanel(selectedNode, state)) : null),
      h('div', {}, create, publisherPanel(state))),
    h('p', { class: 'side-caption' }, h('a', { href: '/static/muse-onboarding.html', target: '_blank', rel: 'noopener' }, '新 Muse 接入指南'), ' · ', h('a', { href: '/static/integration.html', target: '_blank', rel: 'noopener' }, '查看验证与审核接入协议')),
    legacyEvidence(state.model, state.refreshError));
}

function migrationPanel(node) {
  const migration = node.migration;
  return h('section', { class: 'surface panel-body' }, h('h2', {}, '接入统一进度'),
    h('p', {}, migration.state === 'retired' ? '已使用独立执行凭据，旧入口已退役。' : migration.state === 'verified' || migration.link_ready ? '独立任务链路已通过，可以正常接单。旧 hook 停用及管理员凭据切换仍待核对。' : '旧入口已停止新派发。请用本账号独立配置完成自然轮询、定向任务和验收。'),
    h('p', { class: 'field-help' }, '当前联系证据来自独立入口；历史旧入口证据不算本次接入通过。'),
    node.historical_contact ? h('p', { class: 'field-help' }, `历史入口最后联系：${dateText(node.historical_contact.last_poll_at)}`) : null,
    node.historical_execution_evidence?.last_completed ? button('查看旧入口历史任务', 'detail', { class: 'text-button', 'data-id': node.historical_execution_evidence.last_completed.task_id }) : null);
}
