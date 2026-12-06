import { useDevices } from '../stores/deviceStore';
import { showValue } from './DeviceControl';
export function StateSummary({device,testId}){
  const type=useDevices(state=>state.types[device?.deviceTypeId]);
  if(!device)return null;
  return <div className={`state-summary ${device.archived||!device.online||device.stale?'is-stale':''}`} data-testid={testId}>{(type?.capabilities||Object.keys(device.state).map(key=>({key,label:key}))).map(cap=><span key={cap.key} data-capability={cap.key}>{cap.label}：{showValue(device.state[cap.key])}{cap.unit||''}</span>)}</div>;
}
