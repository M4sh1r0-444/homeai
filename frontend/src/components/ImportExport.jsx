import { useState } from 'react';
import { importsApi } from '../api/imports';
import { useSpace } from '../stores/spaceStore';
import { useDevices } from '../stores/deviceStore';
import { exportDraft } from '../floorplan/Editor';

export function ImportExport(){
  const space=useSpace(),[file,setFile]=useState(null),[preview,setPreview]=useState(null),[requestId,setRequestId]=useState(null),[error,setError]=useState(''),[fields,setFields]=useState([]),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
  function failure(e){setError(e.message);setFields(e.fields||[]);}
  async function validate(){
    if(!file)return;
    setBusy(true);setError('');setFields([]);setPreview(null);setMessage('');
    try{
      if(file.size>5*1024*1024)throw new Error('JSON文件不能超过5MiB');
      let payload;try{payload=JSON.parse(await file.text());}catch{throw new Error('JSON无法解析，请检查文件语法');}
      const result=await importsApi.preview(space.base.version,payload);setPreview(result);setRequestId(crypto.randomUUID());
    }catch(e){failure(e);}finally{setBusy(false);}
  }
  async function commit(){
    setBusy(true);setError('');
    try{const result=await importsApi.commit(requestId,preview.importToken);setMessage(`导入成功，空间版本 ${result.floorplanVersion}，新增 ${result.createdCounts.objects} 件物品`);setPreview(null);await space.load(true);await useDevices.getState().load();}
    catch(e){failure(e);if(e.status===409)setPreview(null);}finally{setBusy(false);}
  }
  return <section className="surface import-export"><h2>JSON 导入与导出</h2><p className="hint">仅追加到相同尺寸空间。先预览，再原子提交；任何项目错误都整体拒绝。文件最多5MiB，不含设备实时状态、历史或凭据。</p>
    <button className="small secondary" disabled={busy||space.dirty||!space.base} onClick={async()=>{try{exportDraft(await importsApi.export(),'homeai-space.json');setMessage('已导出服务器当前空间');}catch(e){failure(e);}}}>导出完整空间</button>
    <label>选择 JSON 文件<input aria-label="选择 JSON 文件" type="file" accept=".json,application/json" onChange={e=>{setFile(e.target.files[0]||null);setPreview(null);setError('');setFields([]);}}/></label>
    {space.dirty&&<p className="hint">当前草稿尚未保存，请先保存空间再导入。</p>}
    <div className="editor-toolbar"><button className="small secondary" disabled={busy||!file||space.dirty||!space.base} onClick={validate}>{busy?'处理中…':'校验并预览'}</button>{preview?.valid&&<button className="small" disabled={busy||space.dirty||space.saving} onClick={commit}>确认提交导入</button>}</div>
    {error&&<div className="error" role="alert">{error}{fields.map((f,i)=><p key={i}>{f.path}：{f.message}</p>)}</div>}{message&&<p role="status">{message}</p>}
    {preview&&<div data-testid="import-preview"><h3>{preview.valid?'校验通过，尚未写入空间':'校验失败，未写入空间'}</h3>{preview.errors.map((e,i)=><p className="error" key={i}>{e.path}：{e.message}</p>)}{preview.warnings.map((w,i)=><p key={i}>{w}</p>)}{preview.valid&&<><table><thead><tr><th>新增项</th><th>数量</th></tr></thead><tbody>{Object.entries(preview.preview).map(([key,value])=><tr key={key}><td>{({rooms:'房间',walls:'墙体',objects:'物品',furnitureTypes:'家具模板',deviceTypes:'设备类型',categories:'类别'})[key]}</td><td>{value}</td></tr>)}</tbody></table><p className="hint">预览有效至 {new Date(preview.expiresAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}；空间变更后需重新校验。网络结果不明时可使用同一请求重试提交。</p></>}</div>}
  </section>;
}
