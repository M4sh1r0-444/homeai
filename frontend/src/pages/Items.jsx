import { useEffect, useState } from 'react';
import { useSpace } from '../stores/spaceStore';
import { useDevices } from '../stores/deviceStore';
import { useAuth } from '../stores/authStore';
import { Properties, deleteSelected } from '../floorplan/Properties';
import { showValue } from '../components/DeviceControl';
import { ImportExport } from '../components/ImportExport';

export function Items({ navigate, compact = false }) {
  const space = useSpace();
  const store = useDevices();
  const admin = useAuth((state) => state.user.role === 'admin');
  const [q, setQ] = useState('');
  const [room, setRoom] = useState('');
  const [category, setCategory] = useState('');
  const [showImport, setShowImport] = useState(false);

  useEffect(() => {
    if (!useSpace.getState().document) useSpace.getState().load();
  }, []);

  const templates = Object.fromEntries(space.templates.map((item) => [item.id, item]));
  const projections = Object.fromEntries(store.furniture.map((item) => [item.id, item]));
  const items = (space.document?.objects || []).filter(
    (item) =>
      (!q || item.name.toLocaleLowerCase().includes(q.toLocaleLowerCase())) &&
      (!category || templates[item.typeId]?.category === category) &&
      (!room || (projections[item.id]?.roomId || 'unassigned') === room),
  );
  const hasSelected = Boolean(
    space.selected && space.document?.[space.selected.group]?.some((obj) => obj.id === space.selected.id),
  );

  function select(item, locate = false) {
    space.select('objects', item.id);
    if (locate) navigate('/home');
  }

  return (
    <section className="surface" id="items">
      <h2 className="sr-only">物品管理</h2>
      {admin && (
        <div className="block-head" style={{ justifyContent: 'flex-end' }}>
          <div className="items-head-actions">
            <select
              aria-label="添加物品"
              className="inline-add-select"
              value=""
              onChange={(e) => {
                const template = space.templates.find((t) => t.id === e.target.value);
                if (template) space.add(template);
              }}
            >
              <option value="">+ 添加物品…</option>
              {space.templates
                .filter((t) => !t.archived)
                .map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
            </select>
            {!compact && (
              <button
                type="button"
                className="btn-text accent"
                aria-expanded={showImport}
                onClick={() => setShowImport((v) => !v)}
              >
                {showImport ? '收起导入 / 导出' : '导入 / 导出'}
              </button>
            )}
          </div>
        </div>
      )}

      {space.loading && <p className="muted">读取物品…</p>}
      {space.error && (
        <p className="error" role="alert">
          {space.error}
        </p>
      )}

      <div className="item-filters">
        <label>
          搜索物品
          <input aria-label="搜索物品" value={q} onChange={(e) => setQ(e.target.value)} placeholder="按名称搜索" />
        </label>
        <label>
          房间
          <select aria-label="筛选房间" value={room} onChange={(e) => setRoom(e.target.value)}>
            <option value="">全部房间</option>
            <option value="unassigned">未分配</option>
            {space.document?.rooms.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          类别
          <select aria-label="筛选类别" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">全部类别</option>
            {[...new Set(space.templates.map((t) => t.category))].map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
      </div>

      <div className="table-scroll">
        <table className="table-hairline">
          <thead>
            <tr>
              <th>物品</th>
              <th>房间</th>
              <th>坐标 / 旋转</th>
              <th>状态</th>
              <th style={{ textAlign: 'right' }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const projection = projections[item.id];
              const device = store.devices[projection?.deviceId];
              const template = templates[item.typeId];
              const typeCaps = store.types[device?.deviceTypeId]?.capabilities || [];
              const capMeta = (key) => typeCaps.find((c) => c.key === key);

              return (
                <tr key={item.id} data-selected={space.selected?.id === item.id}>
                  <td>
                    <div className="item-cell">
                      <img
                        className="item-icon"
                        src={template?.imagePath || '/assets/generic.svg'}
                        alt=""
                      />
                      <div className="item-name-col">
                        <strong>{item.name}</strong>
                        <span className="item-sub">{template?.category || '未知类别'}</span>
                      </div>
                    </div>
                  </td>
                  <td className="muted">
                    {space.document.rooms.find((r) => r.id === projection?.roomId)?.name || '未分配'}
                  </td>
                  <td className="muted">
                    {showValue(item.xCm)}, {showValue(item.yCm)} cm / {showValue(item.rotationDeg)}°
                  </td>
                  <td>
                    {device ? (
                      <div className="item-state-list">
                        {Object.entries(device.state).map(([k, v]) => {
                          const meta = capMeta(k);
                          return (
                            <span key={k}>
                              {meta?.label || k}：{showValue(v)}
                              {meta?.unit || ''}
                            </span>
                          );
                        })}
                      </div>
                    ) : (
                      <span className="muted">普通家具</span>
                    )}
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    <div className="row-actions">
                      <button type="button" className="btn-text" onClick={() => select(item)}>
                        选择物品
                      </button>
                      <button type="button" className="btn-text accent" onClick={() => select(item, true)}>
                        在图中定位
                      </button>
                      {admin && (
                        <button
                          type="button"
                          className="btn-text danger"
                          onClick={() => {
                            select(item);
                            deleteSelected();
                          }}
                        >
                          删除物品
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {!items.length && <p className="muted empty-note">没有符合筛选条件的物品。</p>}

      {!compact && admin && hasSelected && (
        <>
          <div className="module-divider" />
          <Properties />
        </>
      )}

      {!compact && admin && showImport && (
        <>
          <div className="module-divider" />
          <ImportExport />
        </>
      )}

      {!compact && space.notice && (
        <p className="muted editor-notice" role="status">
          {space.notice}
        </p>
      )}
    </section>
  );
}
