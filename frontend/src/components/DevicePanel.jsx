import { useDevices } from '../stores/deviceStore';
import { CapabilityControl,showValue } from './DeviceControl';
import { StateSummary } from './StateSummary';
import { useState } from 'react';
import { automationApi } from '../api/automation';
export function DevicePanel({device,onHistory}){
  const [leaseError,setLeaseError]=useState('');
  const types=useDevices(state=>state.types);
  if(!device)return <p className="muted">请选择设备。</p>;
  const capabilities=(types[device.deviceTypeId]?.capabilities||[]).slice().sort((a,b)=>Number(b.dataType==='boolean')-Number(a.dataType==='boolean'));
  const primary=capabilities.find(cap=>cap.dataType==='boolean')?.key??Object.keys(device.state)[0];
  return <><p><strong>{device.name}</strong> · <span data-testid="panel-power">{showValue(device.state[primary])}</span></p><p className="muted">{device.archived?'已归档 · 仅可查询历史':device.online&&!device.stale?'在线':'离线 / 最后确认值'} · 版本 {device.stateVersion}</p><StateSummary device={device} testId="panel-confirmed"/>
    {device.lease&&<p className="hint">{device.lease.source==='scene'?'场景':'手动'}接管至 {new Date(device.lease.expiresAt).toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai'})} <button className="small secondary" onClick={async()=>{try{setLeaseError('');const result=await automationApi.write('/devices/'+device.id+'/resume-auto',{requestId:crypto.randomUUID()});useDevices.getState().ingestDevice(result.device);}catch(e){setLeaseError(e.message);}}}>恢复自动</button></p>}
    {leaseError&&<p role="alert" className="error">{leaseError}</p>}
    {!device.archived&&capabilities.map(cap=>cap.writable?<CapabilityControl key={`${device.id}/${cap.key}`} device={device} capability={cap}/>:<p key={cap.key}>{cap.label}：{showValue(device.state[cap.key])}{cap.unit||''}（只读）</p>)}
    {!capabilities.length&&<p className="hint">能力元数据暂不可用，请重试读取。</p>}
    <p className="hint">状态更新：{new Date(device.updatedAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}<br/>最近在线：{device.lastSeenAt?new Date(device.lastSeenAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):'尚无在线报告'}</p>
    {onHistory&&<button className="small secondary" onClick={onHistory}>查看历史</button>}
  </>;
}
