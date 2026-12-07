// 只序列化当前账号的接入配置；不包含管理员会话令牌或其他账号。
export function connectionConfig(credentials, node, origin) {
  if (!credentials || !node || credentials.account !== node.account) {
    throw new Error('账号配置已变化，请重新查看接入配置。');
  }
  const required = ['account', 'poll_handle', 'exec_token', 'poll_url',
    'step1', 'step2', 'install_instruction'];
  if (required.some((key) => typeof credentials[key] !== 'string' || !credentials[key])
      || !Number.isInteger(credentials.credential_version) || credentials.credential_version < 1) {
    throw new Error('接入配置不完整，请重新读取后复制。');
  }
  const platform = new URL(origin).origin;
  const poll = new URL(credentials.poll_url, platform);
  if (poll.origin !== platform || !['http:', 'https:'].includes(poll.protocol)) {
    throw new Error('轮询地址与当前平台不一致，请重新读取配置。');
  }
  return JSON.stringify({
    account: credentials.account,
    mode: node.mode,
    accept_on: node.accept_on,
    credential_version: credentials.credential_version,
    platform_url: platform,
    poll_url: poll.href,
    poll_handle: credentials.poll_handle,
    exec_token: credentials.exec_token,
    claim_url: `${platform}/api/tasks/claim`,
    finish_url: `${platform}/api/tasks/finish`,
    usage_url: `${platform}/api/usage`,
    step1: credentials.step1,
    step2: credentials.step2,
    install_instruction: credentials.install_instruction,
    ...(credentials.verification ? { verification: {
      ...credentials.verification,
      qualification: node.autonomy?.state || 'unverified',
      requested_mode: node.autonomy?.requested_mode || node.mode,
    } } : {}),
    ...(credentials.usage_collection ? { usage_collection: {
      ...credentials.usage_collection, self_url: `${platform}/api/nodes/self`, report_url: `${platform}/api/usage/report`,
    } } : {}),
    ...(credentials.image_generation ? { image_generation: {
      protocol: 1,
      poll_url: `${poll.href}${poll.search ? '&' : '?'}image_protocol=1`,
      claim_url: `${platform}/api/tasks/claim`,
      upload_url: `${platform}/api/tasks/images`,
      finish_url: `${platform}/api/tasks/finish`,
      note: credentials.image_generation.note,
    } } : {}),
  }, null, 2);
}

export async function writeClipboard(text, clipboard = globalThis.navigator?.clipboard) {
  if (typeof text !== 'string' || !text) throw new Error('没有可复制的配置，请重新读取。');
  if (!clipboard?.writeText) throw new Error('当前浏览器不支持直接复制，请手动复制。');
  try {
    await clipboard.writeText(text);
  } catch {
    throw new Error('复制未完成。请允许浏览器访问剪贴板后重试，或手动复制。');
  }
}
