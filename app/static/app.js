import { request, setToken } from './api.js';
import { h, dateText } from './ui.js';
import { disconnected, overview, tasks, accounts, settings } from './views.js';
import { governanceSubmit, governanceAction, trackGovernance, clearGovernance } from './governance.js';
import { mountPolicy, policyPayload } from './task-policy.js';
import { clearImages, hydrateImages } from './task-images.js';
import { connectionConfig, writeClipboard } from './connection-config.js';

const $ = (id) => document.getElementById(id);
const routes = {
  overview: ['工作台', '关注执行进展，让每一项任务有始有终。'],
  tasks: ['任务中心', '从发布到验收，追踪每一项任务的进展。'],
  accounts: ['账号中心', '管理执行账号，查看接单状态与上报用量。'],
  settings: ['接入与设置', '管理账号接入与凭据，让协作安全地开始。'],
};
const state = {
  view: 'overview', model: null, taskData: null, detail: null,
  filters: { q: '', draft: '', status: '', assignee: '', page: 1 },
  busy: new Set(), listLoading: false, refreshing: false,
  refreshError: false,
  reviewedImages: new Set(),
  credentials: null, selectedAccount: '', revealed: false, credentialCopy: null,
  nodeDraft: { account: '', mode: 'reminder' }, nodeError: '',
};
let session = 0;
let listRequest = 0;
let detailRequest = 0;
let refreshRequest = 0;
let toastTimer;
let detailTrigger;

$('content').addEventListener('change', (event) => {
  const id = event.target.dataset.reviewImage;
  if (!id || !state.detail?.image) return;
  if (event.target.checked) state.reviewedImages.add(id);
  else state.reviewedImages.delete(id);
  const accept = $('content').querySelector('[data-action="accept"]');
  if (accept) accept.disabled = state.busy.has(`accept:${state.detail.task.id}`) ||
    !state.detail.artifacts.every((item) => state.reviewedImages.has(item.id));
});

function notice(message = '', error = false) {
  $('notice').textContent = message;
  $('notice').className = `notice${error ? ' error' : ''}`;
  $('notice').hidden = !message;
  $('notice').setAttribute('role', error ? 'alert' : 'status');
}
function toast(message) {
  clearTimeout(toastTimer);
  $('toast').textContent = message;
  $('toast').hidden = false;
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 5000);
}
function render() {
  const active = document.activeElement;
  const focusSelector = $('content').contains(active) ? (active.id ? `#${CSS.escape(active.id)}`
    : active.dataset.action ? ['action', 'id', 'account', 'field', 'delta', 'status'].filter((key) => active.dataset[key] !== undefined)
      .map((key) => `[data-${key}="${CSS.escape(active.dataset[key])}"]`).join('') : null) : null;
  const connected = Boolean(state.model);
  const [title, description] = routes[state.view];
  $('page-title').textContent = title;
  $('page-description').textContent = description;
  $('breadcrumb-current').textContent = title;
  document.title = `${title} · 算力共享平台`;
  document.querySelectorAll('[data-view]').forEach((link) => {
    if (link.tagName === 'A') {
      if (link.dataset.view === state.view) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
  });
  $('connection-state').className = `connection-state${connected && !state.refreshError ? ' connected' : ''}`;
  $('connection-state').replaceChildren(h('span', { class: 'status-dot' }),
    !connected ? '管理界面未连接' : state.refreshError ? '管理数据刷新失败' : '管理界面已连接');
  $('connection-state').title = '仅表示管理界面能否读取数据。Muse 联系状态请查看账号中心或接入与设置。';
  $('connection-button').textContent = connected ? '断开连接' : '连接平台';
  $('refresh').disabled = !connected || state.refreshing;
  $('refresh').setAttribute('aria-label', state.refreshing ? '正在刷新' : '刷新数据');
  $('new-task').disabled = !connected;
  $('nav-pending').hidden = !connected || !state.model.summary.pending_acceptance;
  $('nav-pending').textContent = connected ? state.model.summary.pending_acceptance : '';
  $('environment-label').textContent = state.model?.environment === 'development' ? '本地开发 · 合成数据' : '公司账号协作';
  $('last-updated').textContent = connected ? `数据更新于 ${dateText(state.model.updated_at)} · 空闲时每 30 秒刷新` : '连接平台后查看团队任务';
  $('content').setAttribute('aria-busy', String(state.refreshing));
  const content = !connected ? disconnected() : ({
    overview: () => overview(state.model, state.refreshError),
    tasks: () => tasks(state),
    accounts: () => accounts(state.model, state.busy, state.refreshError),
    settings: () => settings(state),
  })[state.view]();
  $('content').replaceChildren(content);
  hydrateImages(connected && state.view === 'tasks' ? state.detail : null);
  if (focusSelector) $('content').querySelector(focusSelector)?.focus({ preventScroll: true });
}
function disconnect(showMessage = true) {
  session += 1;
  listRequest += 1;
  detailRequest += 1;
  refreshRequest += 1;
  setToken('');
  clearGovernance();
  clearImages();
  state.reviewedImages.clear();
  state.publisherCredentials = null; state.publisherCopyText = ''; state.publisherCopyError = '';
  $('task-form').reset();
  $('task-policy-fields').replaceChildren();
  Object.assign(state, { model: null, taskData: null, detail: null, credentials: null, credentialCopy: null, revealed: false, refreshing: false, refreshError: false, listLoading: false });
  state.busy.clear();
  document.querySelectorAll('dialog[open]').forEach((dialog) => dialog.close());
  $('admin-token').value = '';
  render();
  if (showMessage) notice('已断开连接，当前页面中的令牌与凭据已清除。');
}
function report(error) {
  if (error.status === 401) {
    disconnect(false);
    notice('连接已失效，请重新输入管理员令牌。', true);
  } else {
    notice(error.message, true);
  }
}
async function refresh() {
  if (state.refreshing) return;
  const current = session;
  const requestId = ++refreshRequest;
  state.refreshing = true;
  render();
  try {
    const model = await request('/api/status');
    if (current !== session || requestId !== refreshRequest) return;
    state.model = model;
    state.refreshError = false;
    notice();
    if (state.view === 'tasks') await loadTasks();
    if (state.detail) await loadDetail(state.detail.task.id, false);
  } catch (error) {
    if (current === session && requestId === refreshRequest) {
      state.refreshError = true;
      report(error);
    }
  } finally {
    if (current === session && requestId === refreshRequest) {
      state.refreshing = false;
      render();
    }
  }
}
async function loadTasks() {
  if (!state.model) return;
  const current = session;
  const requestId = ++listRequest;
  state.listLoading = true;
  render();
  const params = new URLSearchParams({
    q: state.filters.q, status: state.filters.status,
    assignee: state.filters.assignee, page: String(state.filters.page), limit: '12',
  });
  try {
    const data = await request(`/api/tasks?${params}`);
    if (current !== session || requestId !== listRequest) return;
    state.taskData = data;
  } catch (error) {
    if (current === session && requestId === listRequest) report(error);
  } finally {
    if (current === session && requestId === listRequest) {
      state.listLoading = false;
      render();
    }
  }
}
async function loadDetail(id, focus = true) {
  const current = session;
  const requestId = ++detailRequest;
  try {
    const data = await request(`/api/tasks/${encodeURIComponent(id)}`);
    if (current !== session || requestId !== detailRequest || state.view !== 'tasks') return;
    if (state.detail?.task.id !== data.task.id) state.reviewedImages.clear();
    state.detail = data;
    render();
    if (focus) $('detail-title')?.focus({ preventScroll: true });
  } catch (error) {
    if (current === session && requestId === detailRequest) report(error);
  }
}
function navigate(view) {
  const next = Object.hasOwn(routes, view) ? view : 'overview';
  if (state.view !== next) {
    state.publisherCredentials = null; state.publisherCopyText = ''; state.publisherCopyError = '';
    state.detail = null;
    detailRequest += 1;
    state.credentials = null;
    state.credentialCopy = null;
    state.revealed = false;
  }
  state.view = next;
  history.replaceState(null, '', `#${next}`);
  $('navigation').classList.remove('open');
  $('menu-toggle').setAttribute('aria-expanded', 'false');
  $('menu-toggle').setAttribute('aria-label', '展开导航');
  render();
  if (next === 'tasks' && state.model) loadTasks();
}
function openConnect() {
  $('connect-error').textContent = '';
  $('connect-dialog').showModal();
  $('admin-token').focus();
}
function openTask() {
  if (!state.model) return;
  const previous = $('task-assignee').value;
  $('task-assignee').replaceChildren(h('option', { value: '' }, '进入任务池，由可用账号领取'),
    ...state.model.nodes.map((node) => h('option', { value: node.account }, node.account)));
  if (state.model.nodes.some((node) => node.account === previous)) $('task-assignee').value = previous;
  $('task-error').textContent = '';
  mountPolicy($('task-policy-fields'), state.model.role);
  $('task-dialog').showModal();
}
async function mutate(key, path, body, success) {
  if (state.busy.has(key) || !state.model) return;
  const current = session;
  state.busy.add(key);
  render();
  try {
    const result = await request(path, body);
    if (current !== session) return;
    await success(result);
    await refresh();
  } catch (error) {
    if (current === session) throw error;
  } finally {
    if (current === session) {
      state.busy.delete(key);
      render();
    }
  }
}

$('connect-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if ($('connect-submit').disabled) return;
  $('connect-submit').disabled = true;
  $('connect-submit').textContent = '正在连接…';
  $('connect-error').textContent = '';
  const current = ++session;
  setToken($('admin-token').value.trim());
  try {
    const model = await request('/api/status');
    if (current !== session) return;
    state.model = model;
    state.refreshError = false;
    $('admin-token').value = '';
    $('connect-dialog').close();
    notice();
    render();
    if (state.view === 'tasks') await loadTasks();
    toast('已连接工作空间');
  } catch (error) {
    if (current === session) {
      setToken('');
      $('connect-error').textContent = error.message;
    }
  } finally {
    $('connect-submit').disabled = false;
    $('connect-submit').textContent = '连接工作空间';
  }
});
$('task-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if ($('task-submit').disabled) return;
  $('task-submit').disabled = true;
  $('task-submit').textContent = '正在发布…';
  $('task-error').textContent = '';
  const form = new FormData(event.currentTarget);
  try {
    await mutate('publish', '/api/tasks', {
      title: form.get('title'), assignee: form.get('assignee') || null, ...policyPayload(form),
    }, async (result) => {
      $('task-dialog').close();
      $('task-form').reset();
      navigate('tasks');
      await loadDetail(result.id);
      toast('任务已发布，等待账号领取');
    });
  } catch (error) {
    if (error.status === 401) report(error);
    else $('task-error').textContent = error.message;
  } finally {
    $('task-submit').disabled = false;
    $('task-submit').textContent = '发布到任务池';
  }
});
$('rotate-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!state.credentials || $('rotate-submit').disabled) return;
  $('rotate-submit').disabled = true;
  $('rotate-error').textContent = '';
  try {
    await mutate('rotate', '/api/nodes/rotate', {
      account: state.credentials.account, credential_version: state.credentials.credential_version, confirm: true,
    }, (result) => {
      state.credentials = result;
      state.credentialCopy = null;
      state.revealed = false;
      $('rotate-dialog').close();
      toast('凭据已轮换，请更新节点配置并重新验证');
    });
  } catch (error) {
    if (error.status === 401) report(error);
    else $('rotate-error').textContent = error.message;
  } finally {
    $('rotate-submit').disabled = false;
  }
});
let deleteTarget = null;
$('delete-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!deleteTarget || $('delete-submit').disabled) return;
  $('delete-submit').disabled = true;
  $('delete-error').textContent = '';
  try {
    await mutate(`delete:${deleteTarget}`, '/api/nodes/delete', {
      account: deleteTarget, confirm: true,
    }, () => {
      $('delete-dialog').close();
      toast('账号已删除');
    });
  } catch (error) {
    if (error.status === 401) report(error);
    else $('delete-error').textContent = error.message;
  } finally {
    $('delete-submit').disabled = false;
  }
});
let terminateTarget = null;
$('terminate-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!terminateTarget || $('terminate-submit').disabled) return;
  $('terminate-submit').disabled = true;
  $('terminate-error').textContent = '';
  try {
    await mutate(`terminate:${terminateTarget.id}`, '/api/tasks/terminate', {
      id: terminateTarget.id, confirm: true,
    }, () => {
      $('terminate-dialog').close();
      toast('任务已终止');
    });
  } catch (error) {
    if (error.status === 401) report(error);
    else $('terminate-error').textContent = error.message;
  } finally {
    $('terminate-submit').disabled = false;
  }
});
$('content').addEventListener('submit', async (event) => {
  event.preventDefault();
  if (await governanceSubmit(event, state, mutate, render, toast)) return;
  if (event.target.id === 'search-form') {
    const form = new FormData(event.target);
    Object.assign(state.filters, { q: String(form.get('q')).trim(), draft: String(form.get('q')),
      status: String(form.get('status')), assignee: String(form.get('assignee')), page: 1 });
    state.detail = null;
    await loadTasks();
  }
  if (event.target.id === 'node-form') {
    state.nodeError = '';
    try {
      await mutate('node-create', '/api/nodes', { ...state.nodeDraft }, (result) => {
        state.selectedAccount = result.account;
        state.credentials = result;
        state.credentialCopy = null;
        state.revealed = false;
        state.nodeDraft.account = '';
        toast('账号配置已创建，请完成节点验证');
      });
    } catch (error) {
      if (error.status === 401) report(error);
      else {
        state.nodeError = error.message;
        render();
      }
    }
  }
});
$('content').addEventListener('input', (event) => {
  trackGovernance(event);
  if (event.target.id === 'task-search') state.filters.draft = event.target.value;
  if (event.target.id === 'node-account') state.nodeDraft.account = event.target.value;
});
$('content').addEventListener('change', (event) => {
  if (trackGovernance(event)) render();
  if (event.target.id === 'node-mode') state.nodeDraft.mode = event.target.value;
  if (event.target.id === 'credential-account') {
    clearGovernance(); state.governanceError = null;
    state.selectedAccount = event.target.value;
    state.credentials = null;
    state.credentialCopy = null;
    state.revealed = false;
    render();
  }
});
document.addEventListener('click', async (event) => {
  const close = event.target.closest('[data-close]');
  if (close) $(close.dataset.close).close();
  const navigation = event.target.closest('nav a[data-view]');
  if (navigation) {
    event.preventDefault();
    navigate(navigation.dataset.view);
  }
  const target = event.target.closest('[data-action]');
  if (!target || target.disabled) return;
  try {
    if (await governanceAction(target, state, mutate, render, toast)) return;
    switch (target.dataset.action) {
      case 'connect': openConnect(); break;
      case 'refresh': await refresh(); break;
      case 'connection':
        navigate('settings');
        state.selectedAccount = target.dataset.account;
        render();
        $('credential-account')?.focus();
        break;
      case 'view': navigate(target.dataset.view); break;
      case 'filter':
        Object.assign(state.filters, { status: target.dataset.status, q: '', draft: '', assignee: '', page: 1 });
        navigate('tasks');
        break;
      case 'detail':
        detailTrigger = target.dataset.id;
        if (state.view !== 'tasks') navigate('tasks');
        await loadDetail(target.dataset.id);
        break;
      case 'close-detail':
        detailRequest += 1;
        state.detail = null;
        render();
        document.querySelector(`[data-action="detail"][data-id="${CSS.escape(detailTrigger || '')}"]`)?.focus();
        break;
      case 'page':
        state.filters.page += Number(target.dataset.delta);
        await loadTasks();
        break;
      case 'clear-filters':
        Object.assign(state.filters, { q: '', draft: '', status: '', assignee: '', page: 1 });
        await loadTasks();
        break;
      case 'accept':
        await mutate(`accept:${target.dataset.id}`, '/api/tasks/accept', { id: target.dataset.id,
          ...(state.detail?.image ? { reviewed_images: [...state.reviewedImages] } : {}) }, () => toast('验收通过，任务已完成'));
        break;
      case 'terminate':
        terminateTarget = { id: target.dataset.id, title: target.dataset.title || '' };
        $('terminate-title').textContent = terminateTarget.title;
        $('terminate-error').textContent = '';
        $('terminate-dialog').showModal();
        break;
      case 'toggle':
        await mutate(`toggle:${target.dataset.account}`, '/api/nodes/toggle',
          { account: target.dataset.account, accept_on: Number(target.dataset.enabled) },
          () => toast(Number(target.dataset.enabled) ? '已恢复接单' : '已暂停新任务，正在执行的任务不受影响'));
        break;
      case 'credentials': {
        if (state.busy.has('credentials')) break;
        const current = session;
        const account = state.selectedAccount;
        state.credentialCopy = null;
        state.busy.add('credentials');
        render();
        try {
          const result = await request(`/api/nodes/${encodeURIComponent(account)}`);
          if (current === session && state.view === 'settings' && account === state.selectedAccount) {
            state.credentials = result;
            state.credentialCopy = null;
            state.revealed = false;
          }
        } finally {
          if (current === session) { state.busy.delete('credentials'); render(); }
        }
        break;
      }
      case 'reveal':
        state.revealed = !state.revealed;
        render();
        break;
      case 'copy': {
        const credentials = state.credentials;
        if (!credentials || credentials.account !== state.selectedAccount || state.credentialCopy?.pending) break;
        const node = state.model.nodes.find((item) => item.account === state.selectedAccount);
        const field = target.dataset.field;
        const hadFocus = document.activeElement === target;
        const operation = { field, pending: true, error: false, message: '', text: '' };
        state.credentialCopy = operation;
        try {
          const values = { token: credentials.exec_token, handle: credentials.poll_handle,
            poll: new URL(credentials.poll_url, location.origin).href };
          operation.text = field === 'all' ? connectionConfig(credentials, node, location.origin) : values[field];
          // 在点击事件内立即写入，避免异步读取凭据消耗浏览器的用户激活。
          const writing = writeClipboard(operation.text);
          render();
          await writing;
          if (state.credentialCopy === operation) {
            operation.message = field === 'all' ? `已复制 ${credentials.account} 的全部接入配置。` : '已复制所选配置。';
            operation.text = '';
          }
        } catch (error) {
          if (state.credentialCopy === operation) {
            operation.error = true;
            operation.message = error.message;
          }
        } finally {
          if (state.credentialCopy === operation) {
            const restoreFocus = hadFocus && document.activeElement === document.body;
            operation.pending = false;
            render();
            if (restoreFocus) document.querySelector(`[data-action="copy"][data-field="${CSS.escape(field)}"]`)?.focus({ preventScroll: true });
          }
        }
        break;
      }
      case 'rotate':
        if (!state.credentials) break;
        $('rotate-account').textContent = state.credentials.account;
        $('rotate-error').textContent = '';
        $('rotate-dialog').showModal();
        break;
      case 'delete-node':
        deleteTarget = target.dataset.account;
        $('delete-account').textContent = deleteTarget;
        $('delete-error').textContent = '';
        $('delete-dialog').showModal();
        break;
      case 'verify-start':
        await mutate(`verify-start:${target.dataset.account}`, '/api/verification/start',
          { account: target.dataset.account, adapter: '个人 Muse 执行节点', budget: '平台不强制计量预算；仅执行自包含文本任务，生图另行授权', scope_confirmed: true },
          () => toast('验证会话已建立，等待该节点完成 3 个合成测试'));
        break;
      case 'verify-complete':
        await mutate(`verify-complete:${target.dataset.account}`, '/api/verification/complete',
          { account: target.dataset.account, confirm: true },
          () => toast('自主验证已通过'));
        break;
      case 'verify-detail': {
        const node = state.model.nodes.find((n) => n.account === target.dataset.account);
        const a = node?.autonomy;
        if (!a) break;
        $('verify-detail-title').textContent = target.dataset.account;
        const body = $('verify-detail-body');
        body.replaceChildren();
        const line = (label, value) => {
          const p = document.createElement('p');
          const b = document.createElement('strong');
          b.textContent = `${label}：`;
          p.append(b, document.createTextNode(String(value)));
          body.append(p);
        };
        const stateNames = { unverified: '未验证', verifying: '验证中', evidence_pending: '证据待齐', verified: '已通过', needs_authorization: '需重新授权' };
        line('状态', stateNames[a.state] || a.state);
        if (a.id) {
          const remain = Math.max(0, Math.round(a.created + 600 - Date.now() / 1000));
          line('观察期', remain > 0 ? `还剩 ${remain} 秒` : '已满');
          (a.trials || []).forEach((t) => {
            const st = t.state === 'completed' ? (t.passed ? '已通过' : '未通过') : t.state === 'running' ? '进行中' : '排队中';
            line(`合成测试 ${t.sequence}`, `${st}（领取 ${t.claim_count} 次 / 提交 ${t.finish_count} 次）`);
          });
        }
        if (a.missing?.length) line('还缺', a.missing.join('；'));
        $('verify-dialog').showModal();
        break;
      }
    }
  } catch (error) {
    report(error);
  }
});
$('connection-button').addEventListener('click', () => state.model ? disconnect() : openConnect());
$('new-task').addEventListener('click', openTask);
$('refresh').addEventListener('click', refresh);
$('menu-toggle').addEventListener('click', () => {
  const open = $('navigation').classList.toggle('open');
  $('menu-toggle').setAttribute('aria-expanded', String(open));
  $('menu-toggle').setAttribute('aria-label', open ? '收起导航' : '展开导航');
});
window.addEventListener('hashchange', () => {
  if (location.hash !== '#main') navigate(location.hash.slice(1));
});
navigate(location.hash.slice(1));
setInterval(() => {
  // 自动刷新仅在可见、空闲且未编辑/复制时运行，避免清除输入选区或展开的凭据。
  if (!state.model || state.refreshing || state.busy.size || state.view === 'tasks'
      || document.hidden || document.querySelector('dialog[open], .manual-copy[open], .legacy-evidence[open], .governance-details[open], [data-governance][data-dirty=true]')
      || document.activeElement?.matches('input,textarea,select')
      || !window.getSelection()?.isCollapsed) return;
  refresh();
}, 30000);
