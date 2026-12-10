import {api} from './client';

export const automationApi={
  read:(path)=>api(path),
  write:(path,body,method='POST')=>api(path,{method,body}),
  remove:(path)=>api(path,{method:'DELETE'}),
  all:async(path)=>{let items=[],page=1,result;do{result=await api(`${path}${path.includes('?')?'&':'?'}pageSize=100&page=${page++}`);items.push(...result.items);}while(items.length<result.total);return items;},
};
