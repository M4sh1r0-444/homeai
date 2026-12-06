import { api } from './client';
export async function allPages(path) {
  let page = 1, result, items = [];
  do { result = await api(`${path}${path.includes('?') ? '&' : '?'}page=${page++}&pageSize=100`); items.push(...result.items); } while (items.length < result.total && result.items.length);
  return items;
}
export const spacesApi = {
  load: () => api('/floorplans/home'), templates: () => allPages('/furniture-types?includeArchived=true'),
  initialize: document => api('/floorplans/home',{method:'POST',body:{document}}),
  save: (expectedVersion, document) => api('/floorplans/home', {method: 'PUT', body: {expectedVersion, document}}),
};
