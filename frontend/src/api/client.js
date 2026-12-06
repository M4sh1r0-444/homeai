let csrf = null;
let onExpired = () => {};
export function sessionTransport(token, handler) { csrf = token; onExpired = handler; }
export function expireSession() { onExpired(); }
export async function api(path, {method = 'GET', body, timeoutMs = 5000} = {}) {
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (csrf && method !== 'GET') headers['X-CSRF-Token'] = csrf;
  let response;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try { response = await fetch(`/api${path}`, {method, credentials: 'same-origin', headers, signal: controller.signal, body: body === undefined ? undefined : JSON.stringify(body)}); }
  catch { clearTimeout(timer); const error = new Error('无法连接服务或等待超时，结果需核对'); error.uncertain = true; throw error; }
  if (response.status === 204) { clearTimeout(timer); return null; }
  let payload;
  try { payload = await response.json(); }
  catch { const error = new Error('服务响应不完整，结果需核对'); error.uncertain = true; throw error; }
  finally { clearTimeout(timer); }
  if (!response.ok) {
    if (response.status === 401) onExpired();
    const error = new Error(payload.error?.message || '请求失败，请重试');
    error.requestId = payload.error?.requestId;
    error.status = response.status;
    error.code = payload.error?.code;
    error.fields = payload.error?.details?.fields || [];
    throw error;
  }
  return payload;
}
