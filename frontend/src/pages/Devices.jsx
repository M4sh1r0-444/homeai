import { useEffect, useState } from 'react';
import { allPages } from '../api/spaces';
import { useDevices } from '../stores/deviceStore';
import { useSpace } from '../stores/spaceStore';
import { DevicePanel } from '../components/DevicePanel';
import { StateSummary } from '../components/StateSummary';
import { DeviceHistory } from '../components/DeviceHistory';
import { CommandFeedback } from '../components/CommandFeedback';

export function DevicesPage({ navigate }) {
  const store = useDevices();
  const space = useSpace();
  const [ids, setIds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [archives, setArchives] = useState(!!store.devices[store.selectedId]?.archived);
  const [q, setQ] = useState('');
  const [room, setRoom] = useState('');
  const [online, setOnline] = useState('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    allPages('/devices?includeArchived=true')
      .then((items) => {
        if (!active) return;
        for (const item of items) useDevices.getState().ingestDevice(item);
        setIds(items.map((item) => item.id));
        const requested = new URL(location.href).searchParams.get('device');
        if (items.some((item) => item.id === requested)) {
          useDevices.getState().select(requested);
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [retry, archives]);

  const devices = [...new Set([...ids, ...Object.keys(store.devices)])]
    .map((id) => store.devices[id])
    .filter(Boolean)
    .filter(
      (device) =>
        (archives || !device.archived) &&
        (!q || device.name.toLocaleLowerCase().includes(q.toLocaleLowerCase())) &&
        (!room || (device.roomId || 'unassigned') === room) &&
        (!online || (device.online && !device.stale ? 'online' : 'offline') === online)
    );
  const selected = store.devices[store.selectedId];

  return (
    <div className="devices-page">
      <div className="item-filters devices-filters">
        <input
          aria-label="搜索设备"
          placeholder="搜索设备名称…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <select aria-label="设备房间" value={room} onChange={(e) => setRoom(e.target.value)}>
          <option value="">全部房间</option>
          <option value="unassigned">未分配</option>
          {space.document?.rooms.map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </select>
        <select aria-label="连接状态" value={online} onChange={(e) => setOnline(e.target.value)}>
          <option value="">全部状态</option>
          <option value="online">在线</option>
          <option value="offline">离线或过期</option>
        </select>
        <label className="checkbox-inline">
          <input
            type="checkbox"
            checked={archives}
            onChange={(e) => setArchives(e.target.checked)}
          />
          包含归档设备
        </label>
      </div>

      {loading && <p className="muted">正在读取设备…</p>}
      {error && (
        <div className="inline-alert" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="btn-text accent"
            onClick={() => setRetry(retry + 1)}
          >
            重试设备
          </button>
        </div>
      )}

      <div className="module-divider" />

      <div className="devices-layout">
        <section id="devices" className="devices-list-col">
          <div className="block-head">
            <h2>设备列表</h2>
            <span className="muted">{devices.length} 台设备</span>
          </div>
          {!loading && !error && !devices.length ? (
            <p className="muted">暂无符合条件的设备。</p>
          ) : (
            <div className="table-scroll">
              <table className="table-hairline">
                <thead>
                  <tr>
                    <th>设备</th>
                    <th>确认状态</th>
                    <th style={{ textAlign: 'right' }}>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {devices.map((device) => {
                    const isOnline = !device.archived && device.online && !device.stale;
                    return (
                      <tr
                        key={device.id}
                        data-selected={device.id === store.selectedId}
                        onClick={() => store.select(device.id)}
                        style={{ cursor: 'pointer' }}
                      >
                        <td>
                          <span className="device-name-cell">
                            <span className={`dot ${isOnline ? '' : 'muted'}`} />
                            <span>{device.name}</span>
                            {device.archived ? (
                              <span className="device-tag">已归档</span>
                            ) : !isOnline ? (
                              <span className="device-tag">离线</span>
                            ) : null}
                          </span>
                        </td>
                        <td>
                          <StateSummary
                            device={device}
                            testId={device.id === store.selectedId ? 'list-confirmed' : undefined}
                          />
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          <span className="row-actions">
                            <button
                              type="button"
                              className="btn-text accent"
                              onClick={(e) => {
                                e.stopPropagation();
                                store.select(device.id);
                              }}
                            >
                              选择设备
                            </button>
                            {!device.archived && (
                              <button
                                type="button"
                                className="btn-text muted"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  space.select('objects', device.furnitureId);
                                  navigate('/home');
                                }}
                              >
                                在图中定位
                              </button>
                            )}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <div className="devices-detail-col">
          <section id="panel">
            <h2 className="sr-only">控制面板</h2>
            <DevicePanel device={selected} showFaultPopover />
          </section>
          {selected && (
            <>
              <div className="module-divider devices-inner-divider" />
              <DeviceHistory key={selected.id} device={selected} />
            </>
          )}
        </div>
      </div>

      <CommandFeedback compact />
    </div>
  );
}
