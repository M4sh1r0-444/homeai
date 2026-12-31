import { useEffect, useRef, useState } from 'react';
import { useAuth } from '../stores/authStore';
import { useDevices } from '../stores/deviceStore';
import { useSpace } from '../stores/spaceStore';
import { InfoTip } from '../components/InfoTip';
import { showValue } from '../components/DeviceControl';
import { TypeManager } from './Types';
import { Items } from './Items';
import { DevicePanel } from '../components/DevicePanel';
import { StateSummary } from '../components/StateSummary';
import { CommandFeedback } from '../components/CommandFeedback';
import { DevicesPage } from './Devices';
import { Editor, exportDraft } from '../floorplan/Editor';
import { Properties } from '../floorplan/Properties';
import { EnvironmentPage } from './Environment';
import { ScenesPage } from './Scenes';
import { AssistantPage } from './Assistant';
import { SettingsPage } from './Settings';

const pages = [
  ['/home', '空间与控制'],
  ['/items', '物品管理'],
  ['/devices', '设备与历史'],
  ['/types', '类型管理'],
  ['/environment', '环境与温控'],
  ['/scenes', '场景与执行'],
  ['/settings', '策略与绑定'],
  ['/assistant', '家庭助手'],
];

const pageTips = {
  '/types': '能力元数据自动驱动控制控件。示意图均为项目本地原创 SVG，自定义类型可选通用图。',
  '/environment': '进程内环境模拟（℃ / % / lx）；暂停后传感读数仍按 10 真实秒过期。',
  '/scenes': '延时和接管使用真实秒；执行保存配置快照，离开页面后继续。离家时检测到有人或人体读数无效禁止执行。',
  '/settings': '仲裁顺序：安全约束 ＞ 手动控制 ＞ 一键场景 ＞ 环境自动。月份以逗号分隔；接管按真实时间，启停与无人累计按仿真时间。',
  '/assistant': '支持自然语言控制设备、创建/编辑/删除场景、调整布局及新增房间与家具。结构变更、场景改动及高风险指令均先预览后确认；可随时配置个人或全局大模型 API Key，未配置时自动降级本地关键词。',
};

export function Home() {
  const { user, expiresAt, logout } = useAuth();
  const store = useDevices();
  const space = useSpace();
  const [error, setError] = useState('');
  const [route, setRoute] = useState(location.pathname === '/' ? '/home' : location.pathname);
  const [settingsTab, setSettingsTab] = useState(null);
  const [manualTab, setManualTab] = useState({ key: null, tab: 'control' });
  const confirmedDraft = useRef(null);
  const { start, stop } = store;

  const selectedKey = space.selected ? `${space.selected.group}:${space.selected.id}` : null;
  const selectedHasDevice = Boolean(
    space.selected?.group === 'objects' &&
      store.furniture.some((f) => f.id === space.selected.id && f.deviceId),
  );
  const defaultTab = !space.selected || selectedHasDevice ? 'control' : 'properties';
  const inspectorTab = manualTab.key === selectedKey ? manualTab.tab : defaultTab;
  const setInspectorTab = (tab) => setManualTab({ key: selectedKey, tab });

  useEffect(() => {
    start();
    useDevices.setState({ onSpaceVersion: (version) => useSpace.getState().remote(version) });
    useSpace.getState().load();
    return stop;
  }, [start, stop]);

  useEffect(() => {
    const pop = () => setRoute(location.pathname === '/' ? '/home' : location.pathname);
    const guard = (event) => {
      if (useSpace.getState().dirty) {
        event.preventDefault();
        event.returnValue = '';
      }
    };
    window.addEventListener('popstate', pop);
    window.addEventListener('beforeunload', guard);
    return () => {
      window.removeEventListener('popstate', pop);
      window.removeEventListener('beforeunload', guard);
    };
  }, []);

  function navigate(path, options) {
    const leavingEditor = path !== route && (route === '/home' || route === '/items');
    // Each edit, undo or redo creates a new draft. Acknowledging it never marks it saved.
    if (leavingEditor && space.dirty && confirmedDraft.current !== space.document) {
      if (!window.confirm('当前空间尚未保存，保留内存草稿并切换页面？')) return;
      confirmedDraft.current = space.document;
    }
    if (options?.settingsTab) setSettingsTab(options.settingsTab);
    history.pushState(null, '', path + location.search);
    setRoute(path);
    window.scrollTo(0, 0);
  }

  const devices = Object.values(store.devices).filter((device) => !device.archived);
  const selected = store.devices[store.selectedId];
  const rooms = space.document?.rooms || [];
  const primary = (device) =>
    store.types[device.deviceTypeId]?.capabilities.find((cap) => cap.dataType === 'boolean')?.key ??
    Object.keys(device.state)[0];

  const connection = {
    live: '实时连接',
    polling: '轮询模式 · 每2秒对齐',
    reconnecting: '连接中断，正在重连',
    connecting: '正在连接',
    stopped: '未连接',
  }[store.connection];

  const connDot =
    store.connection === 'live'
      ? ''
      : store.connection === 'polling' || store.connection === 'reconnecting'
        ? 'warn'
        : 'muted';

  const saveDot = space.conflict || space.error ? 'danger' : space.dirty || space.saving ? 'warn' : '';
  const pageTitle = pages.find(([p]) => p === route)?.[1] || '空间与控制';
  const roleLabel = user.role === 'admin' ? '管理员' : '家庭成员';
  const expireText = new Date(expiresAt).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' });
  const isHome = !['/assistant', '/settings', '/scenes', '/environment', '/types', '/devices', '/items'].includes(route);
  const admin = user.role === 'admin';

  async function exit() {
    if (space.dirty && !window.confirm('空间尚未保存，退出后草稿仅在当前页面内存保留。确认退出？')) return;
    try {
      await logout();
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <div className="shell">
      <aside>
        <div className="brand">⌂ HOMEAI</div>
        <nav className="nav-list" aria-label="主导航">
          {pages.map(([path, label]) => (
            <a
              key={path}
              href={path + location.search}
              aria-current={route === path || (isHome && path === '/home') ? 'page' : undefined}
              onClick={(event) => {
                if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                navigate(path);
              }}
            >
              {label}
            </a>
          ))}
        </nav>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <div className="topbar-left">
            <h1 className="topbar-title">{pageTitle}</h1>
            {pageTips[route] && <InfoTip text={pageTips[route]} />}
            {(isHome || route === '/items') && (
              <span className="status-dot">
                <span className={`dot ${saveDot}`} />
                <span data-testid="save-status">{space.status}</span>
              </span>
            )}
          </div>
          <div className="topbar-right">
            <InfoTip
              align="right"
              title="连接与同步"
              text="进程内虚拟设备 · 确认后更新。设备状态以服务端回执为准，空间修改独立保存，不写入设备状态。"
            >
              <span className="status-dot">
                <span className={`dot ${connDot}`} />
                <span data-testid="connection">{connection}</span>
              </span>
            </InfoTip>
            <InfoTip
              align="right"
              title={`你好，${user.username}`}
              text={`当前角色：${roleLabel} · 会话到期：${expireText}`}
            >
              <span className="topbar-user">{user.username}</span>
            </InfoTip>
            <button className="btn-text muted" onClick={exit}>
              退出登录
            </button>
          </div>
        </header>

        {(error || store.error) && (
          <div role="alert" className="inline-alert">
            <span>{error || store.error}</span>
            <button className="btn-text accent" onClick={store.load}>
              重试读取
            </button>
          </div>
        )}

        {route === '/assistant' ? (
          <AssistantPage navigate={navigate} />
        ) : route === '/settings' ? (
          <SettingsPage initialTab={settingsTab} onTabConsumed={() => setSettingsTab(null)} />
        ) : route === '/scenes' ? (
          <ScenesPage />
        ) : route === '/environment' ? (
          <EnvironmentPage />
        ) : route === '/types' ? (
          <TypeManager />
        ) : route === '/devices' ? (
          <DevicesPage navigate={navigate} />
        ) : route === '/items' ? (
          <>
            {admin && (
              <div className="toolbar-open" style={{ marginBottom: 14 }}>
                <div className="tool-cluster">
                  <button className="btn-text" disabled={!space.past.length} onClick={() => space.history('undo')}>
                    撤销
                  </button>
                  <button className="btn-text" disabled={!space.future.length} onClick={() => space.history('redo')}>
                    重做
                  </button>
                  <button className="btn-text" onClick={() => exportDraft(space.document)}>
                    导出本地草稿
                  </button>
                  {space.conflict && (
                    <button
                      className="btn-text accent"
                      onClick={() => window.confirm('放弃草稿并加载服务器版本？') && space.load(true)}
                    >
                      重新加载服务器版本
                    </button>
                  )}
                  {space.error && !space.conflict && (
                    <button className="btn-text accent" onClick={space.save}>
                      重试
                    </button>
                  )}
                </div>
                <button disabled={!space.dirty || space.saving || space.conflict} onClick={space.save}>
                  保存空间
                </button>
              </div>
            )}
            <Items navigate={navigate} />
          </>
        ) : (
          <>
            {store.loading && !store.document && <p className="muted">读取空间与确认状态…</p>}
            <div className="home-open">
              <section id="floorplan">
                <Editor showProperties={false} />
              </section>

              <section className="inspector-open" id="panel">
                <h2 className="sr-only">控制面板</h2>
                {admin && (
                  <div className="tabs-open" style={{ marginTop: 0, marginBottom: 16 }}>
                    <button
                      type="button"
                      className={`btn-text ${inspectorTab === 'control' ? 'active' : ''}`}
                      onClick={() => setInspectorTab('control')}
                    >
                      设备控制
                    </button>
                    <button
                      type="button"
                      className={`btn-text ${inspectorTab === 'properties' ? 'active' : ''}`}
                      onClick={() => setInspectorTab('properties')}
                    >
                      空间属性
                    </button>
                  </div>
                )}

                <div style={{ display: inspectorTab === 'control' || !admin ? 'block' : 'none' }}>
                  <DevicePanel device={selected} onHistory={() => navigate('/devices')} showFaultPopover />
                </div>
                {admin && (
                  <div style={{ display: inspectorTab === 'properties' ? 'block' : 'none' }}>
                    <Properties />
                  </div>
                )}
              </section>
            </div>

            <CommandFeedback compact />

            <div className="module-divider" />

            <section id="devices">
              <div className="block-head">
                <h2>设备列表</h2>
                <span className="muted">{devices.length} 台设备</span>
              </div>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>设备</th>
                      <th>房间</th>
                      <th>确认状态</th>
                      <th>连接</th>
                      <th style={{ textAlign: 'right' }}>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {devices.map((device) => {
                      const online = device.online && !device.stale;
                      const roomName = rooms.find((r) => r.id === device.roomId)?.name || '未分配';
                      return (
                        <tr
                          key={device.id}
                          data-selected={device.id === store.selectedId}
                          onClick={() => {
                            store.select(device.id);
                            space.select('objects', device.furnitureId);
                            setManualTab({ key: `objects:${device.furnitureId}`, tab: 'control' });
                          }}
                          style={{ cursor: 'pointer' }}
                        >
                          <td>{device.name}</td>
                          <td className="muted">{roomName}</td>
                          <td>
                            <span
                              className="sr-only"
                              data-testid={device.id === store.selectedId ? 'list-power' : undefined}
                            >
                              {showValue(device.state[primary(device)])}
                            </span>
                            <StateSummary
                              device={device}
                              testId={device.id === store.selectedId ? 'list-confirmed' : undefined}
                            />
                          </td>
                          <td>
                            <InfoTip
                              align="right"
                              text={`更新时间：${new Date(device.updatedAt).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })} · 版本 v${device.stateVersion}`}
                            >
                              <span className="status-dot">
                                <span className={`dot ${online ? '' : 'muted'}`} />
                                {online ? '在线' : '离线 / 状态过期'}
                              </span>
                            </InfoTip>
                          </td>
                          <td style={{ textAlign: 'right' }}>
                            <button
                              className="btn-text accent"
                              onClick={(e) => {
                                e.stopPropagation();
                                store.select(device.id);
                                space.select('objects', device.furnitureId);
                                setManualTab({ key: `objects:${device.furnitureId}`, tab: 'control' });
                              }}
                            >
                              选择设备
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {!devices.length && <p className="muted">暂无设备</p>}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
