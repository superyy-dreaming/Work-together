import { h, field, button, dateText } from './ui.js';
import { writeClipboard } from './connection-config.js';

export const qualificationNames = {
  unverified: '自主能力未验证', verifying: '验证进行中', evidence_pending: '链路通过，授权待核实',
  verified: '受限自主已验证', needs_authorization: '需要补授权', reminder_only: '仅提醒可用', unsupported: '此方式不支持',
};
export const reviewNames = {
  queued: '等待后台预检', waiting_reviewer: '等待审核端', awaiting_human: '等待人工确认',
  accepted: '验收通过', needs_revision: '需要修订', legacy_manual: '历史任务，人工验收',
};
const policyNames = { manual: '人工验收', assisted: 'AI 辅助，人工决定', rules: '规则自动验收', legacy_manual: '历史人工验收' };
const drafts = {};
export function clearGovernance() { Object.keys(drafts).forEach((key) => delete drafts[key]); }
export function trackGovernance(event) {
  const form = event.target.closest('[data-governance]');
  if (!form || !event.target.name) return false;
  drafts[form.id] ||= {};
  drafts[form.id][event.target.name] = event.target.type === 'checkbox' ? event.target.checked : event.target.value;
  form.dataset.dirty = 'true';
  return event.target.name === 'gate';
}
function input(form, name, label, attrs = {}, help = '') {
  const draft = drafts[form]?.[name];
  const attrsWithValue = attrs.type === 'checkbox' ? { checked: draft ?? false } : { value: draft ?? attrs.value ?? '' };
  return field(label, h('input', { id: `${form}-${name}`, name, required: true, maxlength: 2000, ...attrs, ...attrsWithValue }), help);
}
function check(form, name, label) {
  return h('label', { class: 'check-field', for: `${form}-${name}` },
    h('input', { type: 'checkbox', id: `${form}-${name}`, name, checked: drafts[form]?.[name] ?? false }), label);
}
function submit(label, state) {
  return h('button', { type: 'submit', class: 'button button-primary', disabled: state.busy.has('governance') },
    state.busy.has('governance') ? '正在保存…' : label);
}
function feedback(state, area) {
  return state.governanceError?.area === area
    ? h('p', { class: 'field-error', role: 'alert' }, state.governanceError.message) : null;
}
export function qualificationBadge(value) {
  return h('span', { class: `badge ${value?.state === 'verified' ? 'contact-success' : ''}` },
    qualificationNames[value?.state] || qualificationNames.unverified);
}

export function autonomyPanel(node, state) {
  if (!node) return null;
  const value = node.autonomy || { state: 'unverified' };
  const active = value.id && !value.revoked && value.credential_version === node.credential_version;
  const form = 'verification-start';
  const evidenceForm = 'verification-evidence';
  const gate = drafts[evidenceForm]?.gate || 'diagnosis';
  const gates = { diagnosis: '拒绝与限制诊断', permissions: '工具与后台授权', background: '自然后台触发',
    boundaries: '异常与边界演练', observation: '24 小时观察' };
  const actions = active ? h('div', { class: 'governance-actions' },
    button(value.paused ? '恢复测试' : '暂停新测试', 'verification-control',
      { 'data-control': value.paused ? 'resume' : 'pause', disabled: state.busy.has('governance') }),
    button('转为提醒模式', 'verification-control', { 'data-control': 'reminder', disabled: state.busy.has('governance') }),
    button('撤销验证资格', 'verification-control', { 'data-control': 'revoke', disabled: state.busy.has('governance') })) : null;
  const fields = gate === 'permissions' ? [
    h('p', { class: 'muted' }, '仅勾选已在 Muse 权限记录中核实的动作。'),
    ...[['poll', '查询任务'], ['claim', '领取任务'], ['finish', '向本平台回传'], ['background', '后台定期运行']]
      .map(([key, label]) => check(evidenceForm, key, label)),
    input(evidenceForm, 'setup_approvals', '首次设置批准次数', { type: 'number', min: 0, max: 10000 }),
  ] : gate === 'background' ? [
    field('对应测试', h('select', { id: 'evidence-trial', name: 'trial_id' }, value.trials.map((trial) =>
      h('option', { value: trial.id, selected: drafts[evidenceForm]?.trial_id === trial.id }, `第 ${trial.sequence} 次：${trial.passed ? '链路通过' : '尚未通过'}`)))),
    input(evidenceForm, 'run_id', 'Muse 运行记录 ID', {}, '每次必须是不同的自然后台运行上下文。'),
    check(evidenceForm, 'natural', '确认由后台自然触发，没有手动点击运行'),
    input(evidenceForm, 'runtime_approvals', '运行期批准卡次数', { type: 'number', min: 0, max: 10000 }),
    input(evidenceForm, 'owner_interventions', '主人介入次数', { type: 'number', min: 0, max: 10000 }),
  ] : gate === 'boundaries' ? [
    h('p', { class: 'muted' }, '核对客户端日志与服务端结果后逐项登记。网络异常不能判定原执行已停止。'),
    ...[['response_loss', '领取或回传响应丢失后安全重试'], ['pause', '暂停后拒绝新领取，原结果可收尾'],
      ['outage', '端点不可达时保留任务并提示待核对'], ['revocation', '撤权后拒绝新请求，既有执行单独核对']]
      .map(([key, label]) => check(evidenceForm, key, label)),
  ] : gate === 'observation' ? [
    h('p', { class: 'muted' }, `最早登记时间：${dateText(value.created + 86400)}。时间经过本身不构成通过。`),
    check(evidenceForm, 'budget_checked', '已核对观察期用量与约定预算'),
    input(evidenceForm, 'runtime_approvals', '观察期批准卡次数', { type: 'number', min: 0, max: 10000 }),
    input(evidenceForm, 'owner_interventions', '观察期主人介入次数', { type: 'number', min: 0, max: 10000 }),
  ] : [
    field('目前结论', h('select', { id: 'diagnosis-outcome', name: 'outcome' },
      [['pending', '待诊断或限制已解决'], ['needs_authorization', '需要补授权'], ['reminder_only', '仅提醒可用'],
        ['unsupported', '不支持此接入方式']].map(([key, label]) =>
        h('option', { value: key, selected: drafts[evidenceForm]?.outcome === key }, label)))),
    input(evidenceForm, 'reason', '拒绝原话与对应动作', {}, '不要粘贴令牌；记录是工具批准、凭据、后台还是任务范围受限。'),
  ];
  return h('section', { class: 'governance-section' },
    h('div', { class: 'section-heading' }, h('h2', {}, '自主接入验证'), qualificationBadge(value)),
    h('p', { class: 'muted' }, value.legacy ? '历史模式标签尚未验证。建立会话后，新自主领取受资格门槛约束。'
      : '连接、工具权限和自然后台运行分开核对。智能体自报不能单独证明零批准卡。'),
    active ? h('div', {},
      h('dl', { class: 'connection-facts' }, h('dt', {}, '绑定范围'), h('dd', {}, `凭据 v${value.credential_version} · ${value.adapter}`),
        h('dt', {}, '任务及目的地'), h('dd', {}, '公司自包含纯文本，仅回传当前平台'),
        h('dt', {}, '约定预算'), h('dd', {}, `${value.budget}（人工核对，平台未强制计量）`)),
      h('ol', { class: 'verification-trials' }, value.trials.map((trial) =>
        h('li', {}, h('strong', {}, `测试 ${trial.sequence}`),
          h('span', {}, trial.passed ? '链路通过' : trial.state === 'completed' ? '结果不符合标准' : trial.state === 'running' ? '测试已领取' : '等待测试端'),
          h('small', {}, `领取 ${trial.claim_count} 次 · 回传 ${trial.finish_count} 次`)))),
      h('details', { class: 'governance-details' }, h('summary', {}, `查看待核对项（${value.missing.length}）`),
        h('ul', {}, value.missing.map((item) => h('li', {}, item)))),
      h('details', { class: 'governance-details', open: Boolean(drafts[evidenceForm]) },
        h('summary', {}, '登记验证证据'),
        h('form', { id: evidenceForm, 'data-governance': true },
          field('验证关卡', h('select', { name: 'gate', id: 'evidence-gate' },
            Object.entries(gates).map(([key, label]) => h('option', { value: key, selected: gate === key }, label)))),
          fields,
          input(evidenceForm, 'verifier', '核对人'),
          input(evidenceForm, 'reference', '证据位置或记录编号', {}, '由管理员人工核对的记录会注明来源，不视为 Muse 官方自动证明。'),
          feedback(state, evidenceForm), submit('保存核对记录', state))),
      value.evidence.length ? h('details', { class: 'governance-details' },
        h('summary', {}, `已保存证据（${value.evidence.length}）`),
        h('ol', { class: 'evidence-list' }, value.evidence.map((item) => h('li', {},
          h('strong', {}, `${gates[item.gate]} · ${item.source === 'operator' ? '人工核对' : '智能体自报'}`),
          h('p', {}, `${item.payload.verifier} · ${item.payload.reference}`),
          h('small', {}, dateText(item.created)))))) : null,
      actions) :
      h('form', { id: form, 'data-governance': true },
        input(form, 'adapter', '接入方式及版本', {}, '填写实际工具或适配脚本版本；未知时先核对，勿编造。'),
        input(form, 'budget', '试点预算与核对方式', {}, '例如：最多 3 个合成任务，记录前后用量；不代表平台已能强制限制费用。'),
        check(form, 'scope_confirmed', '确认只测试公司纯文本与当前平台回传；启用新自主领取资格门槛'),
        feedback(state, form), submit('建立独立验证会话', state)),
    feedback(state, 'verification-control'));
}

export function publisherPanel(state) {
  if (state.model.role !== 'admin') return h('section', { class: 'surface panel-body' },
    h('h2', {}, '发布者工作空间'), h('p', {}, `当前身份：${state.model.account}`),
    h('p', { class: 'muted' }, '你只能查看、发布和验收自己的任务。审核端的收件箱配置由管理员分发；一个发布者只需一个 hook。'));
  const form = 'publisher-create';
  return h('section', { class: 'surface panel-body publisher-panel' }, h('h2', {}, '发布者与审核收件箱'),
    h('p', { class: 'muted' }, '发布凭据用于创建与人工验收，审核凭据仅用于读取材料和提交建议。请分别交给对应身份。'),
    state.model.publishers?.length ? h('ul', { class: 'publisher-list' }, state.model.publishers.map((item) =>
      h('li', {}, h('div', {}, h('strong', {}, item.account), h('p', { class: 'muted' }, `审核身份：${item.reviewer} · 凭据 v${item.version}`),
        h('details', { class: 'governance-details' }, h('summary', {}, '重新生成凭据'),
          h('form', { id: `publisher-rotate-${item.account}`, 'data-governance': true, 'data-account': item.account },
            h('p', { class: 'warning-copy' }, '原发布令牌、审核令牌和轮询句柄将同时失效。新配置只显示一次。历史任务与结果保留。'),
            check(`publisher-rotate-${item.account}`, 'confirm', '确认旧配置失效，并更新发布端及审核端'),
            feedback(state, `publisher-rotate-${item.account}`), submit('确认重新生成', state)))),
        button(item.enabled ? '暂停授权' : '恢复授权', 'publisher-toggle', {
          'data-account': item.account, 'data-enabled': String(!item.enabled), disabled: state.busy.has('governance') })))) : h('p', { class: 'side-caption' }, '尚未配置发布者。管理员发布的任务继续由管理员人工验收，或显式选择规则自动验收。'),
    h('details', { class: 'governance-details', open: Boolean(drafts[form]) }, h('summary', {}, '新增发布者'),
      h('form', { id: form, 'data-governance': true },
        input(form, 'account', '发布者账号'),
        input(form, 'reviewer', '独立审核账号', {}, '必须与执行身份区分；新开一个旁聊不等于独立身份。'),
        feedback(state, form), submit('生成两套最小权限配置', state))),
    state.publisherCredentials ? h('div', { class: 'credential-export' },
      h('strong', {}, `${state.publisherCredentials.account} 的配置已生成`),
      h('p', { class: 'warning-copy' }, '密钥只展示这一次，离开设置或断开连接会清除页面副本。请分别安全保存，勿发送到普通对话或任务正文。'),
      h('div', { class: 'governance-actions' },
        button('复制发布端配置', 'publisher-copy', { 'data-kind': 'publisher' }, 'copy'),
        button('复制审核 hook 配置', 'publisher-copy', { 'data-kind': 'reviewer' }, 'copy')),
      state.publisherCopyError ? h('div', {}, h('p', { role: 'alert', class: 'field-error' }, state.publisherCopyError),
        field('手动复制配置', h('textarea', { id: 'publisher-manual-copy', readOnly: true, rows: 8 }, state.publisherCopyText))) : null) : null,
    feedback(state, 'publisher-toggle'),
    h('p', { class: 'side-caption' }, '任务回传即生成持久审核作业，关闭网页仍保留。Muse 定时触发及提交权限须另外验证；配置复制不等于 hook 已安装。'));
}

export function reviewPanel(review, task, state) {
  if (!review) return null;
  const job = review.job;
  return h('section', { class: 'detail-section review-section' }, h('h3', {}, '验收与交付'),
    h('p', {}, policyNames[review.policy] || review.policy),
    h('span', { class: 'badge' }, reviewNames[job?.state || review.state] || '等待结果回传'),
    review.publisher ? h('p', { class: 'side-caption' }, `发布者：${review.publisher}`) : null,
    review.criteria?.requirements ? h('p', { class: 'prose' }, review.criteria.requirements) : null,
    review.policy === 'rules' ? h('p', { class: 'side-caption' }, '仅对固定记录排序契约自动决定，全部字段和值必须保留。') : null,
    job?.checks ? h('p', { class: 'side-caption' }, job.checks.note) : null,
    job?.advice ? h('div', {}, h('h3', {}, '审核端建议，尚需人工决定'),
      h('p', {}, { pass: '建议通过', revise: '建议修订', uncertain: '无法确定' }[job.advice.recommendation]),
      h('p', { class: 'prose' }, job.advice.evidence),
      h('p', { class: 'side-caption' }, `审核版本：${job.advice.reviewer_version}`)) : null,
    job?.decision?.startsWith('{') ? h('p', { class: 'prose' }, JSON.parse(job.decision).note) : null,
    review.decisions?.length ? h('details', { class: 'governance-details' },
      h('summary', {}, '查看验收决定历史'),
      h('ul', {}, review.decisions.map((entry) => h('li', {},
        `${dateText(entry.created)} · ${entry.actor} · `,
        entry.decision.startsWith('{') ? JSON.parse(entry.decision).note
          : entry.decision === 'manual_accepted' ? '人工验收通过' : '规则验收通过')))) : null,
    job && task.status === 'pending_acceptance' ? h('details', { class: 'governance-details' },
      h('summary', {}, '记录需修订问题'),
      h('form', { id: 'review-revise', 'data-governance': true },
        input('review-revise', 'note', '问题与修订要求'),
        h('p', { class: 'field-help' }, '只记录意见，不自动重新执行或派发。'),
        feedback(state, 'review-revise'), submit('保存修订意见', state))) : null);
}

export function workerStatus(value) {
  return h('p', { class: 'worker-status' }, h('strong', {}, '后台审核：'),
    value?.state === 'ready' ? '运行中' : value?.state === 'degraded' ? '暂不可用，结果保留待核对' : '状态待确认，结果保留',
    ` · ${value?.queued ?? 0} 项等待预检`,
    h('span', { class: 'usage-caption' }, `最近报告：${dateText(value?.last_seen)}。不依赖网页保持打开。`));
}

export async function governanceSubmit(event, state, mutate, render, toast) {
  const form = event.target.closest('[data-governance]');
  if (!form) return false;
  const data = Object.fromEntries(new FormData(form));
  const node = state.model.nodes.find((item) => item.account === state.selectedAccount);
  let path, body;
  if (form.id === 'verification-start') {
    path = '/api/verification/start';
    body = { ...data, account: node.account, scope_confirmed: data.scope_confirmed === 'on' };
  } else if (form.id === 'verification-evidence') {
    path = '/api/verification/evidence';
    const payload = { ...data };
    for (const element of form.elements) {
      if (element.type === 'checkbox') payload[element.name] = element.checked;
      if (element.type === 'number') payload[element.name] = Number(element.value);
    }
    body = { session_id: node.autonomy.id, gate: data.gate, payload };
  } else if (form.id === 'publisher-create') {
    path = '/api/publishers'; body = data;
  } else if (form.id.startsWith('publisher-rotate-')) {
    const publisher = state.model.publishers.find((item) => item.account === form.dataset.account);
    path = '/api/publishers/rotate';
    body = { account: publisher.account, reviewer: publisher.reviewer, version: publisher.version, confirm: data.confirm === 'on' };
  } else if (form.id === 'review-revise') {
    path = '/api/tasks/revise'; body = { id: state.detail.task.id, note: data.note };
  } else return false;
  state.governanceError = null;
  try {
    await mutate('governance', path, body, (result) => {
      delete drafts[form.id];
      if (path === '/api/publishers' || path === '/api/publishers/rotate') state.publisherCredentials = result;
      if (path.startsWith('/api/verification/')) { state.credentials = null; state.credentialCopy = null; }
      toast('记录已保存');
    });
  } catch (error) {
    state.governanceError = { area: form.id, message: error.message };
    render();
  }
  return true;
}

export async function governanceAction(target, state, mutate, render, toast) {
  const action = target.dataset.action;
  if (action === 'publisher-copy') {
    const cfg = state.publisherCredentials;
    if (!cfg) return true;
    const base = location.origin;
    const value = target.dataset.kind === 'publisher'
      ? { account: cfg.account, publisher_token: cfg.publisher_token, platform_url: base,
        create_url: `${base}/api/tasks`, tasks_url: `${base}/api/tasks`, accept_url: `${base}/api/tasks/accept` }
      : { account: cfg.reviewer, publisher: cfg.account, review_token: cfg.review_token,
        poll_url: new URL(cfg.inbox_poll_url, base).href, poll_interval: 60,
        inbox_url: `${base}/api/reviews/inbox`, claim_url: `${base}/api/reviews/claim`,
        submit_url: `${base}/api/reviews/submit`, ack_url: `${base}/api/reviews/ack`,
        instruction: '一个发布者一个收件箱。空轮询只读 has_event。发现事件后认证领取，核对固定标准，提交建议后确认回执。禁止自审，不使用管理员令牌。不支持后台或持续授权时报告限制。' };
    state.publisherCopyText = JSON.stringify(value, null, 2);
    try {
      await writeClipboard(state.publisherCopyText);
      state.publisherCopyText = '';
      state.publisherCopyError = '';
      toast('配置已复制，请安全保存');
    } catch (error) { state.publisherCopyError = error.message; }
    render();
    return true;
  }
  if (!['verification-control', 'publisher-toggle'].includes(action)) return false;
  const node = state.model.nodes.find((item) => item.account === state.selectedAccount);
  const path = action === 'verification-control' ? '/api/verification/control' : '/api/publishers/toggle';
  const body = action === 'verification-control'
    ? { session_id: node.autonomy.id, action: target.dataset.control }
    : { account: target.dataset.account, enabled: target.dataset.enabled === 'true' };
  state.governanceError = null;
  try {
    await mutate('governance', path, body, () => {
      state.credentials = null; state.credentialCopy = null;
      toast('已更新授权设置，既有执行不会自动终止');
    });
  } catch (error) {
    state.governanceError = { area: action, message: error.message };
    render();
  }
  return true;
}
