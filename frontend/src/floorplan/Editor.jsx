import { useEffect, useRef, useState } from 'react';
import { useSpace } from '../stores/spaceStore';
import { useDevices } from '../stores/deviceStore';
import { useAuth } from '../stores/authStore';
import { showValue } from '../components/DeviceControl';
import { snapPoint } from './adapter';
import { Properties, deleteSelected } from './Properties';
import { StateSummary } from '../components/StateSummary';

export function exportDraft(value,filename='homeai-local-draft.json') {
  const link=window.document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
  link.href=url;link.download=filename;link.click();URL.revokeObjectURL(url);
}
export function Editor() {
  const space=useSpace(),devices=useDevices(),admin=useAuth(state=>state.user.role==='admin');
  const svg=useRef(null),drag=useRef(null),[preview,setPreview]=useState(null),[tool,setTool]=useState('select'),[anchor,setAnchor]=useState(null),[view,setView]=useState(null),[initial,setInitial]=useState({width:600,height:500});
  const document=space.document,viewport=view||{x:0,y:0,w:document?.widthCm||600,h:document?.heightCm||500};
  useEffect(()=>{if(!useSpace.getState().document)useSpace.getState().load();},[]);
  function point(event){const p=new DOMPoint(event.clientX,event.clientY).matrixTransform(svg.current.getScreenCTM().inverse());return{xCm:p.x,yCm:p.y};}
  function start(event,group,item){
    if(tool!=='select')return;
    event.stopPropagation();space.select(group,item.id);
    if(!admin||event.button!==0)return;
    drag.current={group,item,origin:point(event),client:{x:event.clientX,y:event.clientY}};svg.current.setPointerCapture(event.pointerId);
  }
  function canvasDown(event){
    if(event.button!==0)return;
    if(tool==='pan'){drag.current={pan:true,client:{x:event.clientX,y:event.clientY},view:viewport};svg.current.setPointerCapture(event.pointerId);return;}
    if(!admin||!['wall','room'].includes(tool))return;
    const at=snapPoint(point(event),document);
    if(!anchor){setAnchor(at);return;}
    if(Math.hypot(at.xCm-anchor.xCm,at.yCm-anchor.yCm)<1)return;
    const id=crypto.randomUUID();
    if(tool==='wall')space.edit(doc=>doc.walls.push({id,start:anchor,end:at,thicknessCm:20,heightCm:280}));
    else{
      if(!Math.abs(at.xCm-anchor.xCm)||!Math.abs(at.yCm-anchor.yCm))return;
      const name=window.prompt('房间名称','新房间');
      if(name)space.edit(doc=>doc.rooms.push({id,name,xCm:(at.xCm+anchor.xCm)/2,yCm:(at.yCm+anchor.yCm)/2,widthCm:Math.abs(at.xCm-anchor.xCm),depthCm:Math.abs(at.yCm-anchor.yCm)}));
    }
    setAnchor(null);setTool('select');space.select(tool==='wall'?'walls':'rooms',id);
  }
  function move(event){
    const current=drag.current;
    if(current?.pan){const box=svg.current.getBoundingClientRect();setView({...current.view,x:current.view.x-(event.clientX-current.client.x)*current.view.w/box.width,y:current.view.y-(event.clientY-current.client.y)*current.view.h/box.height});return;}
    if(current||anchor)setPreview(snapPoint(point(event),document));
  }
  function finish(event){
    const current=drag.current;if(!current)return;
    // A selection must not move an off-grid object or dirty the draft.
    if(!current.pan && Math.hypot(event.clientX-current.client.x,event.clientY-current.client.y)>2){const{group,item,origin}=current,at=snapPoint(point(event),document),dx=at.xCm-origin.xCm,dy=at.yCm-origin.yCm;
      if(Math.abs(dx)+Math.abs(dy)>2){
        if(group==='walls')space.update(group,item.id,{start:{xCm:item.start.xCm+dx,yCm:item.start.yCm+dy},end:{xCm:item.end.xCm+dx,yCm:item.end.yCm+dy}});
        else space.move(group,item.id,item.xCm+dx,item.yCm+dy);
      }
    }drag.current=null;setPreview(null);
  }
  function zoom(factor){setView({x:viewport.x+viewport.w*(1-factor)/2,y:viewport.y+viewport.h*(1-factor)/2,w:viewport.w*factor,h:viewport.h*factor});}
  const selected=space.selected&&document?.[space.selected.group].find(item=>item.id===space.selected.id);
  return <><div className="section-title"><h2>平面图</h2><span data-testid="save-status">{space.status}</span></div>
    {space.error&&<div role="alert" className="error">{space.error}<p>{space.conflict?<button className="small secondary" onClick={()=>window.confirm('放弃本地草稿并读取服务器版本？')&&space.load(true)}>重新加载服务器版本</button>:<button className="small secondary" onClick={()=>document?space.save():space.load()}>重试</button>} <button className="small secondary" disabled={!document} onClick={()=>exportDraft(document)}>导出本地草稿</button></p></div>}
    {space.notice&&<p className="hint" role="status">{space.notice}</p>}{space.loading&&<p>正在读取空间…</p>}
    {space.notFound&&admin&&!document&&<form onSubmit={event=>{event.preventDefault();space.initialize(initial.width,initial.height);}}><p>尚无空间，可创建空白空间（cm），不会覆盖已有数据。</p><label>空间宽度<input type="number" min="1" max="100000" required value={initial.width} onChange={e=>setInitial({...initial,width:Number(e.target.value)})}/></label><label>空间高度<input type="number" min="1" max="100000" required value={initial.height} onChange={e=>setInitial({...initial,height:Number(e.target.value)})}/></label><button>创建空白空间</button></form>}
    {!document&&!space.loading&&!space.error&&<p>尚无空间，请按README运行显式初始化命令。</p>}
    {document&&<><div className="editor-toolbar">
      {admin&&<><button className="small secondary" aria-pressed={tool==='select'} onClick={()=>{setTool('select');setAnchor(null);}}>选择</button><button className="small secondary" aria-pressed={tool==='wall'} onClick={()=>{setTool('wall');setAnchor(null);}}>画墙</button><button className="small secondary" onClick={()=>{setTool('room');setAnchor(null);}}>绘制房间</button><button className="small secondary" onClick={space.addRoom}>添加房间</button>
        <button className="small secondary" disabled={!space.past.length} onClick={()=>space.history('undo')}>撤销</button><button className="small secondary" disabled={!space.future.length} onClick={()=>space.history('redo')}>重做</button><button className="small secondary" disabled={!selected||space.selected.group!=='objects'} onClick={()=>space.update('objects',selected.id,{rotationDeg:(selected.rotationDeg+90)%360})}>旋转90°</button><button className="small secondary" disabled={!selected} onClick={deleteSelected}>删除</button><button className="small" disabled={!space.dirty||space.saving||space.conflict} onClick={space.save}>保存空间</button>
        <select aria-label="布放类型" value="" onChange={event=>{const type=space.templates.find(item=>item.id===event.target.value);if(type)space.add(type);}}><option value="">选择类型布放…</option>{space.templates.filter(type=>!type.archived).map(type=><option key={type.id} value={type.id}>{type.name}</option>)}</select></>}
      <button className="small secondary" onClick={()=>{setTool('pan');setAnchor(null);}}>平移</button><button className="small secondary" onClick={()=>zoom(.8)}>放大</button><button className="small secondary" onClick={()=>zoom(1.25)}>缩小</button><button className="small secondary" onClick={()=>setView(null)}>全图</button>
    </div><p className="hint">20cm 网格 · 端点15cm捕捉 · {({select:'拖动结束后保存',wall:'依次点击两个端点',room:'依次点击矩形对角点',pan:'拖动画布平移'})[tool]}</p>
      {admin&&<div className="template-strip">{space.templates.filter(t=>!t.archived).map(t=><button key={t.id} draggable className="template-card secondary" title={`拖放${t.name}`} onDragStart={event=>event.dataTransfer.setData('application/homeai-type',t.id)} onClick={()=>space.add(t)}><img src={t.imagePath} alt=""/>{t.name}</button>)}</div>}
      <svg ref={svg} className="floorplan editor-canvas" data-testid="editor-canvas" viewBox={`${viewport.x} ${viewport.y} ${viewport.w} ${viewport.h}`} aria-label="家庭平面图" onPointerDown={canvasDown} onPointerMove={move} onPointerUp={finish} onPointerCancel={()=>{drag.current=null;setPreview(null);}} onDragOver={event=>event.preventDefault()} onDrop={event=>{event.preventDefault();if(!admin)return;const template=space.templates.find(t=>t.id===event.dataTransfer.getData('application/homeai-type'));if(template){const at=snapPoint(point(event),document);space.add(template,at.xCm,at.yCm);}}}>
        <defs><pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M20 0H0V20" fill="none" stroke="#cfddd2" strokeWidth="1"/></pattern></defs><rect width={document.widthCm} height={document.heightCm} fill="url(#grid)"/>
        {document.rooms.map(room=><g key={room.id} onPointerDown={event=>start(event,'rooms',room)}><rect className={`room ${space.selected?.id===room.id?'selected':''}`} x={room.xCm-room.widthCm/2} y={room.yCm-room.depthCm/2} width={room.widthCm} height={room.depthCm}/><text x={room.xCm} y={room.yCm-room.depthCm/2+30} textAnchor="middle" pointerEvents="none">{room.name}</text></g>)}
        {document.walls.map(wall=><g key={wall.id} role="button" tabIndex={0} aria-label="选择墙体" onPointerDown={event=>start(event,'walls',wall)} onKeyDown={event=>event.key==='Enter'&&space.select('walls',wall.id)}><line x1={wall.start.xCm} y1={wall.start.yCm} x2={wall.end.xCm} y2={wall.end.yCm} stroke={space.selected?.id===wall.id?'#bb873a':'#527365'} strokeWidth={wall.thicknessCm}/><circle cx={wall.start.xCm} cy={wall.start.yCm} r="6" fill="#1e594b"/><circle cx={wall.end.xCm} cy={wall.end.yCm} r="6" fill="#1e594b"/></g>)}
        {document.objects.map(item=>{
          const projection=devices.furniture.find(obj=>obj.id===item.id),device=devices.devices[projection?.deviceId],template=space.templates.find(t=>t.id===item.typeId);
          const primary=devices.types[device?.deviceTypeId]?.capabilities.find(cap=>cap.dataType==='boolean')?.key??Object.keys(device?.state||{})[0];
          const offset=drag.current?.item?.id===item.id&&preview?{x:preview.xCm-drag.current.origin.xCm,y:preview.yCm-drag.current.origin.yCm}:{x:0,y:0};
          return <g key={item.id} data-object-id={item.id} onPointerDown={event=>start(event,'objects',item)} onClick={()=>space.select('objects',item.id)} tabIndex={0} role="button" aria-label={`选择${item.name}`} onKeyDown={event=>event.key==='Enter'&&space.select('objects',item.id)} transform={`translate(${item.xCm+offset.x} ${item.yCm+offset.y}) rotate(${item.rotationDeg})`}>
            <rect x={-Math.max(item.widthCm,90)/2} y={-item.depthCm/2} width={Math.max(item.widthCm,90)} height={item.depthCm+50} fill="transparent"/><rect className={`object-box ${space.selected?.id===item.id?'selected':''}`} x={-item.widthCm/2} y={-item.depthCm/2} width={item.widthCm} height={item.depthCm}/><image href={template?.imagePath||'/assets/generic.svg'} x={-item.widthCm/2} y={-item.depthCm/2} width={item.widthCm} height={item.depthCm} pointerEvents="none"/><circle className={device&&(!device.online||device.stale||device.archived)?'lamp offline':device?.state[primary]?'lamp active':'lamp'} r="8"/>
            <text y={item.depthCm/2+22} textAnchor="middle" pointerEvents="none">{item.name}</text><text data-testid={device?.id===devices.selectedId?'floor-power':undefined} y={item.depthCm/2+44} textAnchor="middle" pointerEvents="none">{device?`${device.online&&!device.stale?'':'离线 / '}${showValue(device.state[primary])}`:'家具'}</text>
          </g>;
        })}{anchor&&preview&&<line x1={anchor.xCm} y1={anchor.yCm} x2={preview.xCm} y2={preview.yCm} stroke="#bd8733" strokeWidth="5" strokeDasharray="10 5" pointerEvents="none"/>}
      </svg><StateSummary device={devices.devices[devices.selectedId]} testId="floor-confirmed"/>{!document.objects.length&&<p className="muted">暂无物品，从类型库布放家具。</p>}{admin&&<Properties/>}
    </>}
  </>;
}
