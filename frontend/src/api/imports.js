import { api } from './client';
export const importsApi={
  export:()=>api('/furniture/export'),
  preview:(floorplanVersion,payload)=>api('/furniture/import/validate',{method:'POST',body:{floorplanVersion,payload}}),
  commit:(requestId,importToken)=>api('/furniture/import/commit',{method:'POST',body:{requestId,importToken}}),
};
