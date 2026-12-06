let token = '';

export function setToken(value) {
  token = value;
}

export class RequestError extends Error {
  constructor(message, status, code) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function request(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store',
      credentials: 'omit',
    });
  } catch {
    throw new RequestError(body === undefined
      ? '暂时无法连接平台，请检查网络后重试。'
      : '请求结果尚未确认。请刷新并核对当前状态，不要重复提交。', 0, 'network');
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new RequestError('平台返回了无法读取的响应，请刷新后核对状态。', response.status, 'invalid_response');
  }
  if (!response.ok) {
    throw new RequestError(data.error || '操作未完成，请刷新后重试。', response.status, data.code);
  }
  return data;
}
