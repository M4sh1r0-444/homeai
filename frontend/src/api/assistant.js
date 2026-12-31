import { api } from './client';

export const assistant = {
  getConfig: () => api('/ai/config'),
  saveConfig: (body) => api('/ai/config', { method: 'PUT', body, timeoutMs: 8000 }),
  clearConfig: (scope) =>
    api('/ai/config?scope=' + encodeURIComponent(scope), { method: 'DELETE', timeoutMs: 8000 }),
  testConfig: (body) => api('/ai/config/test', { method: 'POST', body, timeoutMs: 15000 }),
  getPermissions: () => api('/ai/permissions'),
  savePermissions: (body) => api('/ai/permissions', { method: 'PUT', body, timeoutMs: 8000 }),
  clearPermissionAudit: () => api('/ai/permissions/audit', { method: 'DELETE', timeoutMs: 8000 }),
  plan: (text, mode, clarification, history = []) =>
    api('/ai/plan', {
      method: 'POST',
      body: { requestId: crypto.randomUUID(), text, mode, clarification, history },
      timeoutMs: 32000,
    }),
  executePlan: (body) => api('/ai/execute', { method: 'POST', body, timeoutMs: 15000 }),
  cancelPlan: (parseId) =>
    api('/ai/cancel', {
      method: 'POST',
      body: { requestId: crypto.randomUUID(), parseId },
      timeoutMs: 8000,
    }),
  read: (id) => api('/nl/executions/' + id),
};
