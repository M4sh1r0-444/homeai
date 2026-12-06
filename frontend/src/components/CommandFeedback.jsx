import { useDevices } from '../stores/deviceStore';
export function CommandFeedback(){
  const store=useDevices();
  return <section className="surface"><div className="section-title"><h2>命令反馈</h2><button className="small secondary" onClick={store.queryPending}>查询未完成命令</button></div>{store.notices.length?<ul className="command-list">{store.notices.map(item=><li key={item.requestId} data-testid="command-feedback"><strong>{({pending:'已受理，等待执行',sent:'已下发，等待确认',success:'执行成功',failed:'设备执行失败',timeout:'等待确认超时',skipped:'动作已跳过',cancelled:'已取消',rejected:'请求未受理'})[item.status]}</strong> · {item.capability}<code>{item.requestId}</code>{(item.errorCode||item.message)&&<span className="error">{item.message||item.errorCode}</span>}</li>)}</ul>:<p className="muted">暂无命令。受理不代表执行成功。</p>}</section>;
}
