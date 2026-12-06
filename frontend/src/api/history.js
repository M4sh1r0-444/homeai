import { api } from './client';
export const historyApi={
  logs:(id,{capability,start,end,page})=>{const query=new URLSearchParams({capability,page,pageSize:50});if(start)query.set('from',start);if(end)query.set('to',end);return api(`/devices/${encodeURIComponent(id)}/state-logs?${query}`);},
};
