import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../stores/authStore';
import { useDevices } from '../stores/deviceStore';
import { useSpace } from '../stores/spaceStore';
import { StatusNote } from '../components/StatusNote';
import { showValue } from '../components/DeviceControl';
import { FaultControls } from '../components/FaultControls';
import { TypeManager } from './Types';
import { Items } from './Items';
import { DevicePanel } from '../components/DevicePanel';
import { StateSummary } from '../components/StateSummary';
import { CommandFeedback } from '../components/CommandFeedback';
import { DevicesPage } from './Devices';
import { Editor, exportDraft } from '../floorplan/Editor';
import { EnvironmentPage } from './Environment';
import { ScenesPage } from './Scenes';
import { AssistantPage } from './Assistant';
import { SettingsPage } from './Settings';

const pages = [
  ['/home','空间与控制'], ['/items','物品管理'], ['/devices','设备与历史'], ['/types','类型管理'],
  ['/environment','环境与温控'], ['/scenes','场景与执行'], ['/settings','策略与绑定'], ['/assistant','家庭助手'],
];

export function Home() {
  const {user,expiresAt,logout}=useAuth(),store=useDevices(),space=useSpace();
  const [error,setError]=useState(''),[route,setRoute]=useState(location.pathname);
  const confirmedDraft=useRef(null);
  const {start,stop}=store;
  useEffect(()=>{start();useDevices.setState({onSpaceVersion:version=>useSpace.getState().remote(version)});useSpace.getState().load();return stop;},[start,stop]);
  useEffect(()=>{
    const pop=()=>setRoute(location.pathname),guard=event=>{if(useSpace.getState().dirty){event.preventDefault();event.returnValue='';}};
    window.addEventListener('popstate',pop);window.addEventListener('beforeunload',guard);
    return()=>{window.removeEventListener('popstate',pop);window.removeEventListener('beforeunload',guard);};
  },[]);
  function navigate(path){
    const leavingEditor=path!==route&&(route==='/home'||route==='/items');
    // Each edit, undo or redo creates a new draft. Acknowledging it never marks it saved.
    if(leavingEditor&&space.dirty&&confirmedDraft.current!==space.document){
      if(!window.confirm('当前空间尚未保存，保留内存草稿并切换页面？'))return;
      confirmedDraft.current=space.document;
    }
    history.pushState(null,'',path+location.search);setRoute(path);window.scrollTo(0,0);
  }
  const devices=Object.values(store.devices).filter(device=>!device.archived),selected=store.devices[store.selectedId];
  const primary=device=>store.types[device.deviceTypeId]?.capabilities.find(cap=>cap.dataType==='boolean')?.key??Object.keys(device.state)[0];
  const connection={live:'实时连接',polling:'轮询模式 · 每2秒对齐',reconnecting:'连接中断，正在重连',connecting:'正在连接',stopped:'未连接'}[store.connection];
  async function exit(){if(space.dirty&&!window.confirm('空间尚未保存，退出后草稿仅在当前页面内存保留。确认退出？'))return;try{await logout();}catch(e){setError(e.message);}}
  return <div className="shell"><aside><div className="brand">⌂ HOMEAI</div><div className="nav-active">家庭工作台</div>
      {pages.map(([path,label])=>
        <a key={path} href={path+location.search}
          aria-current={route===path?'page':undefined}
          onClick={event=>{
            if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
            event.preventDefault();
            navigate(path);
          }}>{label}</a>)}
      <p className="hint">进程内虚拟设备<br/>确认后更新</p></aside>
    <main className="workspace"><header><div><p className="eyebrow">家庭工作台 · 虚拟设备</p><h1>你好，{user.username}</h1></div><button className="secondary" onClick={exit}>退出登录</button></header>
      <div className="session-line"><span>当前角色：<strong>{user.role==='admin'?'管理员':'家庭成员'}</strong></span><span data-testid="connection">{connection}</span><span>会话到期：{new Date(expiresAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}</span></div>
      {(error||store.error)&&<p role="alert" className="error">{error||store.error} <button className="small secondary" onClick={store.load}>重试读取</button></p>}<StatusNote/>
      {route==='/assistant'?<AssistantPage/>:route==='/settings'?<SettingsPage/>:route==='/scenes'?<ScenesPage/>:route==='/environment'?<EnvironmentPage/>:route==='/types'?<TypeManager/>:route==='/devices'?<DevicesPage navigate={navigate}/>:route==='/items'?<><div className="surface editor-toolbar"><span data-testid="save-status">{space.status}</span>{user.role==='admin'&&<><button className="small" disabled={!space.dirty||space.saving||space.conflict} onClick={space.save}>保存空间</button><button className="small secondary" disabled={!space.past.length} onClick={()=>space.history('undo')}>撤销</button><button className="small secondary" disabled={!space.future.length} onClick={()=>space.history('redo')}>重做</button><button className="small secondary" onClick={()=>exportDraft(space.document)}>导出本地草稿</button>{space.conflict&&<button className="small secondary" onClick={()=>window.confirm('放弃草稿并加载服务器版本？')&&space.load(true)}>重新加载服务器版本</button>}{space.error&&!space.conflict&&<button className="small secondary" onClick={space.save}>重试</button>}</>}</div><Items navigate={navigate}/></>:<>
        {store.loading&&!store.document&&<p>读取空间与确认状态…</p>}
        <div className="control-layout"><section className="surface" id="floorplan"><Editor/></section><section className="surface" id="panel"><h2>控制面板</h2><DevicePanel device={selected} onHistory={()=>navigate('/devices')}/></section></div>
        <section className="surface" id="devices"><h2>设备列表</h2><div className="table-scroll"><table><thead><tr><th>设备</th><th>确认状态</th><th>连接 / 更新时间</th><th>版本</th><th>操作</th></tr></thead><tbody>{devices.map(device=><tr key={device.id} data-selected={device.id===store.selectedId}><td>{device.name}</td><td><span data-testid={device.id===store.selectedId?'list-power':undefined}>{showValue(device.state[primary(device)])}</span><StateSummary device={device} testId={device.id===store.selectedId?"list-confirmed":undefined}/></td><td>{device.online&&!device.stale?'在线':'离线 / 状态过期'}<br/><small>{new Date(device.updatedAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}</small></td><td>{device.stateVersion}</td><td><button className="small secondary" onClick={()=>{store.select(device.id);space.select('objects',device.furnitureId);}}>选择设备</button></td></tr>)}</tbody></table></div>{!devices.length&&<p>暂无设备</p>}</section>
        <CommandFeedback/>
        {user.role==='admin'&&selected&&<section className="surface"><FaultControls device={selected}/></section>}
        <Items navigate={navigate} compact/>
      </>}
      <footer>进程内虚拟设备 · 原创 SVG 2D · 可通过家庭助手控制设备和执行场景。</footer>
    </main></div>;
}
