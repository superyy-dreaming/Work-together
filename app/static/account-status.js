import { h, button, dateText } from './ui.js';

const labels = { not_connected: '自动采集未接通', reported: '节点上报，自动来源待核实', recent: '近期结构化上报',
  stale: '数据待更新', reset_due: '重置时间已到，等待新采样', unavailable: '采集异常，保留上次值',
  unsupported: '结构化采集未接通', auth_required: '采集授权待核对' };
const periods = { weekly: '周额度', monthly: '月额度', daily: '日额度', custom: '自定义周期', unknown: '周期待核对' };
const pct = (value) => Number.isFinite(value) ? `${Number(value.toFixed(2))}%` : null;

export function usageSummary(value) {
  if (!value) return { main: '剩余未知', state: labels.not_connected, used: '', period: periods.unknown };
  const remaining = pct(value.remaining_pct);
  const last = pct(value.last_remaining_pct);
  return { main: remaining ? `${value.state === 'recent' || value.state === 'reported' ? '' : '上次'}剩余 ${remaining}` : '剩余未知',
    state: labels[value.state] || '采集状态未知', used: pct(value.used_pct) ? `上次已用 ${pct(value.used_pct)}` : value.metering === 'unmetered' ? '来源报告为非百分比计量' : '',
    period: periods[value.period] || periods.unknown, previous: !remaining && last ? `上一周期剩余 ${last}` : '' };
}

export function usageCell(value, stale = false) {
  const summary = usageSummary(value);
  return h('div', { class: 'account-usage' }, h('strong', { class: 'usage-value' }, summary.main),
    h('span', { class: 'usage-caption' }, stale ? '页面数据待刷新' : summary.state),
    h('span', { class: 'usage-caption' }, [summary.used, summary.period].filter(Boolean).join(' · ')),
    summary.previous ? h('span', { class: 'usage-caption' }, summary.previous) : null,
    value?.sampled_at ? h('span', { class: 'usage-caption' }, `采样：${dateText(value.sampled_at, true)}`) : null,
    value?.source ? h('span', { class: 'usage-caption' }, `来源：${value.source}`) : null,
    value?.reset_at ? h('span', { class: 'usage-caption' }, `重置：${dateText(value.reset_at)}`) : null,
    h('span', { class: 'usage-caption' }, value?.additional ? `附加额度上次剩余：${value.additional.remaining} ${value.additional.unit}` : '附加额度：未知'),
    value?.reason ? h('span', { class: 'field-help' }, value.reason) : null);
}

export function executionCell(node, stale = false) {
  const slot = node.execution;
  const known = slot && Number.isInteger(slot.running) && Number.isInteger(slot.untracked);
  return h('div', {}, h('strong', {}, stale ? '占用待刷新' : !known || slot.state === 'needs_review' ? '执行待核对' : `${slot.running}/${slot.capacity} ${slot.running ? '执行中' : '空闲'}`),
    h('span', { class: 'usage-caption' }, '仅本平台任务'),
    (slot?.tasks || []).map((task) => button(task.title, 'detail', { class: 'text-button account-task-link', 'data-id': task.id })),
    node.migration ? h('span', { class: 'usage-caption' }, node.migration.state === 'retired' ? '旧入口已退役' : '旧入口迁移中，共用一个执行槽') : null);
}
