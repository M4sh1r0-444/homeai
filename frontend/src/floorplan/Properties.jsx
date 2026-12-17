import { useSpace } from '../stores/spaceStore';
import { useDevices } from '../stores/deviceStore';
export function deleteSelected() {
  const space = useSpace.getState(), selected = space.selected;
  if (!selected) return;
  const projection = useDevices.getState().furniture.find(item => item.id === selected.id);
  const message = selected.group === 'rooms' ? '删除房间会重新计算物品归属，保留家具。' : projection?.deviceId ? '删除会归档关联设备并保留历史。未发送的关联动作将取消，场景和自动化绑定可能需要重新配置。已保存删除的撤销将创建新实例。' : '删除选中对象？';
  if (window.confirm(message)) space.remove();
}
export function Properties() {
  const space = useSpace(), selected = space.selected && space.document?.[space.selected.group].find(obj=>obj.id===space.selected.id);
  if (!selected) return <p className="hint">选择房间、墙或物品查看属性。</p>;
  const group=space.selected.group, template=space.templates.find(item=>item.id===selected.typeId);
  const change = patch => space.update(group,selected.id,patch);
  return <div className="object-properties"><strong>空间属性（cm / °）</strong>
    {group!=='walls'&&<label>名称<input aria-label="物品名称" maxLength={100} value={selected.name} onChange={event=>change({name:event.target.value})}/></label>}
    {(group==='walls'?['thicknessCm','heightCm']:group==='rooms'?['xCm','yCm','widthCm','depthCm']:['xCm','yCm','widthCm','depthCm','heightCm','rotationDeg']).map(key=><label key={key}>{({xCm:'X坐标',yCm:'Y坐标',widthCm:'宽度',depthCm:'深度',heightCm:'高度',rotationDeg:'旋转',thicknessCm:'墙厚'})[key]}<input aria-label={key} type="number" step="any" value={selected[key]} onChange={event=>change({[key]:key==='rotationDeg'?((Number(event.target.value)%360)+360)%360:Number(event.target.value)})}/></label>)}
    {group==='walls'&&['start','end'].flatMap(end=>['xCm','yCm'].map(key=><label key={end+key}>{end} {key}<input type="number" aria-label={`${end}.${key}`} value={selected[end][key]} onChange={e=>change({[end]:{...selected[end],[key]:Number(e.target.value)}})}/></label>))}
    {group==='objects'&&<><label>移动到房间<select aria-label="移动到房间" value="" onChange={e=>space.moveToRoom(selected.id,e.target.value)}><option value="">选择房间中心…</option>{space.document.rooms.map(room=><option key={room.id} value={room.id}>{room.name}</option>)}</select></label>
    <p className="hint">所属房间：{space.document.rooms.find(r=>r.id===useDevices.getState().furniture.find(f=>f.id===selected.id)?.roomId)?.name||'未分配'}（保存后计算）</p>
    {template?.attributeDefinitions.map(cap=><label key={cap.key}>{cap.label}{cap.dataType==='boolean'?<input type="checkbox" checked={selected.attributes[cap.key]??cap.defaultValue} onChange={e=>change({attributes:{...selected.attributes,[cap.key]:e.target.checked}})}/>:cap.dataType==='enum'?<select aria-label={`静态${cap.label}`} value={selected.attributes[cap.key]??cap.defaultValue} onChange={e=>change({attributes:{...selected.attributes,[cap.key]:e.target.value}})}>{cap.options.map(value=><option key={value}>{value}</option>)}</select>:<input type="number" min={cap.min} max={cap.max} step={cap.step} value={selected.attributes[cap.key]??cap.defaultValue} onChange={e=>change({attributes:{...selected.attributes,[cap.key]:Number(e.target.value)}})}/>}</label>)}</>}
    <button className="small secondary" onClick={deleteSelected}>删除选中</button>
  </div>;
}
