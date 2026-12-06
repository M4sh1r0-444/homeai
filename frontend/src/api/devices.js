import { api } from './client';
import { allPages } from './spaces';

// Only this directory knows HTTP paths. HTTP acceptance is a Command, never Device state.
export const devicesApi = {
  state: () => api('/state'),
  floorplan: () => api('/floorplans/home'),
  furniture: async () => ({items: await allPages('/furniture')}),
  types: async () => ({items: await allPages('/device-types?includeArchived=true')}),
  send: (id, request) => api(`/devices/${encodeURIComponent(id)}/commands`, {method: 'POST', body: request}),
  command: (id) => api(`/commands/${encodeURIComponent(id)}`),
  active: async () => {
    let page = 1, result, items = [];
    do { result = await api(`/commands?page=${page++}&pageSize=100`); items.push(...result.items); } while (items.length < result.total && result.items.length);
    return items;
  },
  fault: (id, kind, durationSeconds = 60) => api(`/simulator/devices/${encodeURIComponent(id)}/fault`, {method: 'POST', body: {kind, durationSeconds}}),
};
