import { useEffect,useState } from 'react';
import { useDevices } from '../stores/deviceStore';
import { historyApi } from '../api/history';
import { showValue } from './DeviceControl';
const local=value=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',fractionalSecondDigits:3,hour12:false}).format(new Date(value));
const iso=value=>value?new Date(`${value.length===16?value+':00':value}+08:00`).toISOString():'';

export function DeviceHistory({device}){
  const type=useDevices(state=>state.types[device.deviceTypeId]),capabilities=type?.capabilities||[];
  const [key,setKey]=useState(''),[range,setRange]=useState({start:'',end:''}),[draft,setDraft]=useState({start:'',end:''}),[page,setPage]=useState(1),[result,setResult]=useState(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[retry,setRetry]=useState(0);
  const capability=capabilities.find(cap=>cap.key===key)||capabilities.find(cap=>cap.dataType==='number')||capabilities[0],capKey=capability?.key;
  useEffect(()=>{
    if(!capKey)return;
    let active=true;setLoading(true);setError('');
    historyApi.logs(device.id,{capability:capKey,...range,page}).then(value=>{if(active)setResult(value);}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[device.id,device.stateVersion,capKey,range,page,retry]);
  const rows=result?.items||[],numeric=capability?.dataType==='number',numbers=rows.filter(row=>typeof row.value==='number'&&Number.isFinite(row.value));
  const min=Math.min(...numbers.map(row=>row.value)),max=Math.max(...numbers.map(row=>row.value)),pad=min===max?(capability?.step||1):0;
  const t0=numbers.length?Date.parse(numbers[0].at):0,t1=numbers.length?Date.parse(numbers.at(-1).at):1;
  const x=row=>40+(t1===t0 ? .5 : (Date.parse(row.at)-t0)/(t1-t0))*480,y=row=>180-(row.value-min+pad)/(max-min+2*pad)*140;
  return <section className="surface history"><h2>状态历史</h2><p className="hint">真实确认值变化记录 · 上海时间 · 当前页按时间升序，不补造数据。</p>
    {capability?<><label>历史能力<select aria-label="历史能力" value={capKey} onChange={e=>{setKey(e.target.value);setPage(1);}}>{capabilities.map(cap=><option key={cap.key} value={cap.key}>{cap.label}{cap.unit?` (${cap.unit})`:''}</option>)}</select></label>
    <form className="history-filters" onSubmit={event=>{event.preventDefault();try{const value={start:iso(draft.start),end:iso(draft.end)};if(value.start&&value.end&&value.start>value.end)throw new Error('开始时间不能晚于结束时间');setRange(value);setPage(1);}catch(e){setError(e.message);}}}><label>开始时间<input aria-label="历史开始时间" type="datetime-local" value={draft.start} onChange={e=>setDraft({...draft,start:e.target.value})}/></label><label>结束时间<input aria-label="历史结束时间" type="datetime-local" value={draft.end} onChange={e=>setDraft({...draft,end:e.target.value})}/></label><button className="small secondary">查询历史</button><button type="button" className="small secondary" onClick={()=>{setDraft({start:'',end:''});setRange({start:'',end:''});setPage(1);}}>全部时间</button></form>
    {loading?<p data-testid="history-loading">正在读取真实历史…</p>:error?<p className="error" role="alert">{error} <button className="small secondary" onClick={()=>setRetry(retry+1)}>重试历史</button></p>:!rows.length?<p data-testid="history-empty" className="muted">暂无状态变化。当前能力或时间区间内没有真实记录。</p>:<>
      {numeric&&numbers.length>0?<><svg className="history-chart" data-testid="history-chart" viewBox="0 0 560 225" role="img" aria-label={`${capability.label}真实历史折线图`}><path d="M40 25V185H530" fill="none" stroke="#91afa0"/><text x="4" y="35">{showValue(max+pad)}</text><text x="4" y="184">{showValue(min-pad)}</text><polyline points={numbers.map(row=>`${x(row)},${y(row)}`).join(' ')} fill="none" stroke="#187562" strokeWidth="3"/>{numbers.map(row=><circle key={row.id} data-log-id={row.id} cx={x(row)} cy={y(row)} r="4" fill="#b98532"><title>{local(row.at)}：{showValue(row.value)}{capability.unit}</title></circle>)}<text x="40" y="215">{local(numbers[0].at)}</text><text x="530" y="215" textAnchor="end">{local(numbers.at(-1).at)}</text></svg>{numbers.length===1&&<p className="hint">仅一条真实记录，尚不能形成趋势。</p>}</>:<p className="hint">布尔或枚举以事件记录呈现，不连成连续数值曲线。</p>}
      <div className="table-scroll"><table data-testid="history-events"><thead><tr><th>确认时间</th><th>能力 / 值</th><th>状态版本</th></tr></thead><tbody>{rows.map(row=><tr key={row.id} data-log-id={row.id}><td>{local(row.at)}</td><td>{capability.label}：{showValue(row.value)}{capability.unit||''}</td><td>{row.stateVersion}</td></tr>)}</tbody></table></div>
      <div className="editor-toolbar"><button className="small secondary" disabled={page===1} onClick={()=>setPage(page-1)}>上一页历史</button><span>第{page}页 / 共{result.total}条</span><button className="small secondary" disabled={page*50>=result.total} onClick={()=>setPage(page+1)}>下一页历史</button></div>
    </> }</>:<p className="muted">能力元数据尚不可用，无法选择历史。</p>}
  </section>;
}
