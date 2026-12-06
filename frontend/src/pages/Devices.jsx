import { useEffect,useState } from 'react';
import { allPages } from '../api/spaces';
import { useDevices } from '../stores/deviceStore';
import { useSpace } from '../stores/spaceStore';
import { useAuth } from '../stores/authStore';
import { DevicePanel } from '../components/DevicePanel';
import { StateSummary } from '../components/StateSummary';
import { DeviceHistory } from '../components/DeviceHistory';
import { CommandFeedback } from '../components/CommandFeedback';
import { FaultControls } from '../components/FaultControls';

export function DevicesPage({navigate}){
  const store=useDevices(),space=useSpace(),admin=useAuth(state=>state.user.role==='admin');
  const [ids,setIds]=useState([]),[loading,setLoading]=useState(true),[error,setError]=useState(''),[retry,setRetry]=useState(0),[archives,setArchives]=useState(!!store.devices[store.selectedId]?.archived),[q,setQ]=useState(''),[room,setRoom]=useState(''),[online,setOnline]=useState('');
  useEffect(()=>{
    let active=true;setLoading(true);setError('');
    allPages('/devices?includeArchived=true').then(items=>{
      if(!active)return;
      for(const item of items)useDevices.getState().ingestDevice(item);
      setIds(items.map(item=>item.id));
      const requested=new URL(location.href).searchParams.get('device');
      if(items.some(item=>item.id===requested))useDevices.getState().select(requested);
    }).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[retry,archives]);
  const devices=[...new Set([...ids,...Object.keys(store.devices)])].map(id=>store.devices[id]).filter(Boolean).filter(device=>(archives||!device.archived)&&(!q||device.name.toLocaleLowerCase().includes(q.toLocaleLowerCase()))&&(!room||(device.roomId||'unassigned')===room)&&(!online||(device.online&&!device.stale?'online':'offline')===online));
  const selected=store.devices[store.selectedId];
  return <><section className="surface"><h2>设备与历史</h2><div className="item-filters"><label>搜索设备<input aria-label="搜索设备" value={q} onChange={e=>setQ(e.target.value)}/></label><label>设备房间<select aria-label="设备房间" value={room} onChange={e=>setRoom(e.target.value)}><option value="">全部房间</option><option value="unassigned">未分配</option>{space.document?.rooms.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label><label>连接状态<select aria-label="连接状态" value={online} onChange={e=>setOnline(e.target.value)}><option value="">全部状态</option><option value="online">在线</option><option value="offline">离线或过期</option></select></label><label className="checkbox"><input type="checkbox" checked={archives} onChange={e=>setArchives(e.target.checked)}/>包含归档设备</label></div></section>
    {loading&&<p>正在读取设备…</p>}{error&&<p className="error" role="alert">{error} <button className="small secondary" onClick={()=>setRetry(retry+1)}>重试设备</button></p>}
    <div className="devices-layout"><section className="surface" id="devices"><h2>设备列表</h2>{!loading&&!error&&!devices.length&&<p>暂无符合条件的设备。</p>}<div className="table-scroll"><table><thead><tr><th>设备 / 连接</th><th>确认状态 / 更新</th><th>操作</th></tr></thead><tbody>{devices.map(device=><tr key={device.id} data-selected={device.id===store.selectedId}><td>{device.name}<br/><small>{device.archived?'已归档':device.online&&!device.stale?'在线':'离线 / 状态过期'}</small></td><td><StateSummary device={device} testId={device.id===store.selectedId?'list-confirmed':undefined}/><small>{new Date(device.updatedAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}</small></td><td><button className="small secondary" onClick={()=>store.select(device.id)}>选择设备</button>{!device.archived&&<button className="small secondary" onClick={()=>{space.select('objects',device.furnitureId);navigate('/home');}}>在图中定位</button>}</td></tr>)}</tbody></table></div></section>
      <div><section className="surface" id="panel"><h2>控制面板</h2><DevicePanel device={selected}/></section>{selected&&<DeviceHistory key={selected.id} device={selected}/>}</div>
    </div><CommandFeedback/>{admin&&selected&&!selected.archived&&<section className="surface"><FaultControls device={selected}/></section>}
  </>;
}
