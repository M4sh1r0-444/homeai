import { api } from './client';
import { allPages } from './spaces';
export const catalogApi = {
  categories: () => allPages('/categories'),
  types: () => allPages('/device-types?includeArchived=true'),
  templates: () => allPages('/furniture-types?includeArchived=true'),
  category: body => api('/categories', {method: 'POST', body}),
  save: (resource, value) => { const {id, version, archived, ...fields} = value; void archived;
    return api(`/${resource}${id ? `/${id}` : ''}`, {method: id ? 'PUT' : 'POST', body: {...fields, ...(id ? {expectedVersion: version} : {})}}); },
  archive: (resource, value) => api(`/${resource}/${value.id}?expectedVersion=${value.version}`, {method: 'DELETE'}),
};
