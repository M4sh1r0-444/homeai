import { useEffect, useState } from 'react';
import { useSpace } from '../stores/spaceStore';
import { useDevices } from '../stores/deviceStore';
import { useAuth } from '../stores/authStore';
import { Properties, deleteSelected } from '../floorplan/Properties';
import { showValue } from '../components/DeviceControl';
import { ImportExport } from '../components/ImportExport';

export function Items({navigate, compact=false}) {
  const space=useSpace(), store=useDevices(), admin=useAuth(state=>state.user.role==='admin');
  const [q,setQ]=useState(''),[room,setRoom]=useState(''),[category,setCategory]=useState('');
  useEffect(()=>{if(!useSpace.getState().document)useSpace.getState().load();},[]);
  const templates=Object.fromEntries(space.templates.map(item=>[item.id,item]));
  const projections=Object.fromEntries(store.furniture.map(item=>[item.id,item]));
  const items=(space.document?.objects||[]).filter(item=>(!q||item.name.toLocaleLowerCase().includes(q.toLocaleLowerCase()))&&(!category||templates[item.typeId]?.category===category)&&(!room||(projections[item.id]?.roomId||'unassigned')===room));
  function select(item,locate=false){space.select('objects',item.id);if(locate)navigate('/home');}
  return <section className="surface" id="items"><h2>物品管理</h2>{space.loading&&<p>读取物品…</p>}{space.error&&<p className="error" role="alert">{space.error}</p>}
    <div className="item-filters"><label>搜索物品<input aria-label="搜索物品" value={q} onChange={e=>setQ(e.target.value)} placeholder="按名称搜索"/></label><label>房间<select aria-label="筛选房间" value={room} onChange={e=>setRoom(e.target.value)}><option value="">全部房间</option><option value="unassigned">未分配</option>{space.document?.rooms.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label><label>类别<select aria-label="筛选类别" value={category} onChange={e=>setCategory(e.target.value)}><option value="">全部类别</option>{[...new Set(space.templates.map(t=>t.category))].map(c=><option key={c}>{c}</option>)}</select></label></div>
    {admin&&<label>添加物品<select aria-label="添加物品" value="" onChange={e=>{const template=space.templates.find(t=>t.id===e.target.value);if(template)space.add(template);}}><option value="">选择模板…</option>{space.templates.filter(t=>!t.archived).map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label>}
    <div className="table-scroll"><table><thead><tr><th>物品 / 类别</th><th>房间</th><th>坐标 / 旋转</th><th>确认状态</th><th>操作</th></tr></thead><tbody>{items.map(item=>{const projection=projections[item.id],device=store.devices[projection?.deviceId];return <tr key={item.id} data-selected={space.selected?.id===item.id}><td><img className="type-image" src={templates[item.typeId]?.imagePath||'/assets/generic.svg'} alt=""/>{item.name}<br/><small>{templates[item.typeId]?.category||'未知类别'}</small></td><td>{space.document.rooms.find(r=>r.id===projection?.roomId)?.name||'未分配'}</td><td>{showValue(item.xCm)}, {showValue(item.yCm)} cm / {showValue(item.rotationDeg)}°</td><td>{device?Object.entries(device.state).map(([k,v])=><div key={k}>{k}: {showValue(v)}</div>):'普通家具'}</td><td><button className="small secondary" onClick={()=>select(item)}>选择物品</button><button className="small secondary" onClick={()=>select(item,true)}>在图中定位</button>{admin&&<button className="small secondary" onClick={()=>{select(item);deleteSelected();}}>删除物品</button>}</td></tr>;})}</tbody></table></div>
    {!items.length&&<p className="muted">没有符合筛选条件的物品。</p>}
    {!compact&&admin&&<><Properties/><ImportExport/></>}{!compact&&space.notice&&<p role="status">{space.notice}</p>}
  </section>;
}
