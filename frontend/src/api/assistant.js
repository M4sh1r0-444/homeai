import { api } from './client';

const post = (path, body) => api('/nl/' + path, { method: 'POST', body, timeoutMs: 8000 });

export const assistant = {
  parse: (text, mode, clarification) => post('parse', { requestId: crypto.randomUUID(), text, mode, clarification }),
  execute: body => post('execute', body),
  cancel: parseId => post('cancel', { requestId: crypto.randomUUID(), parseId }),
  read: id => api('/nl/executions/' + id),
};
