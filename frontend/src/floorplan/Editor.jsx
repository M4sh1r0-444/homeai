import { useEffect, useRef, useState } from 'react';
import { useSpace } from '../stores/spaceStore';
import { useDevices } from '../stores/deviceStore';
import { useAuth } from '../stores/authStore';
import { showValue } from '../components/DeviceControl';
import { InfoTip } from '../components/InfoTip';
import { Popover } from '../components/Popover';
import { StateSummary } from '../components/StateSummary';
import { dragOffset, snapPoint } from './adapter';
import { Properties, deleteSelected } from './Properties';

export function exportDraft(value, filename = 'homeai-local-draft.json') {
  const link = window.document.createElement('a');
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function Editor({ showProperties = true }) {
  const space = useSpace();
  const devices = useDevices();
  const admin = useAuth((state) => state.user.role === 'admin');
  const svg = useRef(null);
  const drag = useRef(null);
  const [preview, setPreview] = useState(null);
  const [drawingEnd, setDrawingEnd] = useState(null);
  const [tool, setTool] = useState('select');
  const [anchor, setAnchor] = useState(null);
  const [view, setView] = useState(null);
  const [initial, setInitial] = useState({ width: 600, height: 500 });

  const document = space.document;
  const viewport = view || { x: 0, y: 0, w: document?.widthCm || 600, h: document?.heightCm || 500 };

  useEffect(() => {
    if (!useSpace.getState().document) useSpace.getState().load();
  }, []);

  function point(event) {
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.current.getScreenCTM().inverse());
    return { xCm: p.x, yCm: p.y };
  }

  function start(event, group, item) {
    if (tool !== 'select' || event.button !== 0 || drag.current) return;
    event.preventDefault();
    event.stopPropagation();
    space.select(group, item.id);
    if (!admin) return;
    drag.current = {
      group,
      item,
      origin: point(event),
      pointerId: event.pointerId,
      client: { x: event.clientX, y: event.clientY },
    };
    svg.current.setPointerCapture(event.pointerId);
  }

  function canvasDown(event) {
    if (event.button !== 0 || drag.current) return;
    event.preventDefault();
    if (tool === 'pan') {
      drag.current = {
        pan: true,
        pointerId: event.pointerId,
        client: { x: event.clientX, y: event.clientY },
        view: viewport,
      };
      svg.current.setPointerCapture(event.pointerId);
      return;
    }
    if (!admin || !['wall', 'room'].includes(tool)) return;
    const at = snapPoint(point(event), document);
    if (!anchor) {
      setAnchor(at);
      setDrawingEnd(null);
      return;
    }
    if (Math.hypot(at.xCm - anchor.xCm, at.yCm - anchor.yCm) < 1) return;
    const id = crypto.randomUUID();
    if (tool === 'wall') {
      space.edit((doc) => doc.walls.push({ id, start: anchor, end: at, thicknessCm: 20, heightCm: 280 }));
    } else {
      if (!Math.abs(at.xCm - anchor.xCm) || !Math.abs(at.yCm - anchor.yCm)) return;
      const name = window.prompt('房间名称', '新房间');
      if (name) {
        space.edit((doc) =>
          doc.rooms.push({
            id,
            name,
            xCm: (at.xCm + anchor.xCm) / 2,
            yCm: (at.yCm + anchor.yCm) / 2,
            widthCm: Math.abs(at.xCm - anchor.xCm),
            depthCm: Math.abs(at.yCm - anchor.yCm),
          }),
        );
      }
    }
    setAnchor(null);
    setDrawingEnd(null);
    setTool('select');
    space.select(tool === 'wall' ? 'walls' : 'rooms', id);
  }

  function offset(event, current) {
    if (Math.hypot(event.clientX - current.client.x, event.clientY - current.client.y) <= 2) return null;
    return dragOffset(current, point(event), document);
  }

  function move(event) {
    const current = drag.current;
    if (!current) {
      if (anchor) setDrawingEnd(snapPoint(point(event), document));
      return;
    }
    if (event.pointerId !== current.pointerId) return;
    if (current.pan) {
      const scale = svg.current.getScreenCTM().a;
      setView({
        ...current.view,
        x: current.view.x - (event.clientX - current.client.x) / scale,
        y: current.view.y - (event.clientY - current.client.y) / scale,
      });
      return;
    }
    const delta = offset(event, current);
    setPreview(delta && { group: current.group, id: current.item.id, ...delta });
  }

  function cancel(event) {
    if (drag.current?.pointerId !== event.pointerId) return;
    drag.current = null;
    setPreview(null);
  }

  function finish(event) {
    const current = drag.current;
    if (current?.pointerId !== event.pointerId) return;
    cancel(event);
    if (current.pan) return;
    const delta = offset(event, current);
    if (!delta || (!delta.dx && !delta.dy)) return;
    const { group, item } = current;
    const translate = (p) => ({ xCm: p.xCm + delta.dx, yCm: p.yCm + delta.dy });
    space.update(
      group,
      item.id,
      group === 'walls' ? { start: translate(item.start), end: translate(item.end) } : translate(item),
    );
  }

  function translation(group, item) {
    const moving = preview?.group === group && preview.id === item.id;
    const x = group === 'objects' ? item.xCm : 0;
    const y = group === 'objects' ? item.yCm : 0;
    return `translate(${x + (moving ? preview.dx : 0)} ${y + (moving ? preview.dy : 0)})`;
  }

  function zoom(factor) {
    setView({
      x: viewport.x + (viewport.w * (1 - factor)) / 2,
      y: viewport.y + (viewport.h * (1 - factor)) / 2,
      w: viewport.w * factor,
      h: viewport.h * factor,
    });
  }

  const selected = space.selected && document?.[space.selected.group].find((item) => item.id === space.selected.id);
  const activeTemplates = space.templates.filter((t) => !t.archived);

  return (
    <>
      {space.loading && !document && <p className="muted">正在读取空间…</p>}

      {space.notFound && admin && !document && (
        <form
          className="init-space-form"
          onSubmit={(event) => {
            event.preventDefault();
            space.initialize(initial.width, initial.height);
          }}
        >
          <p className="muted">尚无空间，可创建空白空间（cm），不会覆盖已有数据。</p>
          <div className="init-space-fields">
            <label>
              空间宽度
              <input
                type="number"
                min="1"
                max="100000"
                required
                value={initial.width}
                onChange={(e) => setInitial({ ...initial, width: Number(e.target.value) })}
              />
            </label>
            <label>
              空间高度
              <input
                type="number"
                min="1"
                max="100000"
                required
                value={initial.height}
                onChange={(e) => setInitial({ ...initial, height: Number(e.target.value) })}
              />
            </label>
          </div>
          <div>
            <button type="submit">创建空白空间</button>
          </div>
        </form>
      )}

      {!document && !space.loading && !space.error && !(space.notFound && admin) && (
        <p className="muted">尚无空间，请按 README 运行显式初始化命令。</p>
      )}

      {document && (
        <>
          {admin && (
            <div className="toolbar-open">
              <div className="tool-cluster">
                <button
                  type="button"
                  className="btn-text"
                  aria-pressed={tool === 'select'}
                  onClick={() => {
                    setTool('select');
                    setAnchor(null);
                    setDrawingEnd(null);
                  }}
                >
                  选择
                </button>
                <button
                  type="button"
                  className="btn-text"
                  aria-pressed={tool === 'wall'}
                  onClick={() => {
                    setTool('wall');
                    setAnchor(null);
                    setDrawingEnd(null);
                  }}
                >
                  画墙
                </button>
                <button
                  type="button"
                  className="btn-text"
                  aria-pressed={tool === 'room'}
                  onClick={() => {
                    setTool('room');
                    setAnchor(null);
                    setDrawingEnd(null);
                  }}
                >
                  绘制房间
                </button>

                <span className="tool-gap" aria-hidden="true" />

                <button
                  type="button"
                  className="btn-text"
                  disabled={!space.past.length}
                  onClick={() => space.history('undo')}
                >
                  撤销
                </button>
                <button
                  type="button"
                  className="btn-text"
                  disabled={!space.future.length}
                  onClick={() => space.history('redo')}
                >
                  重做
                </button>
                <button
                  type="button"
                  className="btn-text"
                  disabled={!selected || space.selected.group !== 'objects'}
                  onClick={() =>
                    space.update('objects', selected.id, { rotationDeg: (selected.rotationDeg + 90) % 360 })
                  }
                >
                  旋转90°
                </button>
                <button type="button" className="btn-text danger" disabled={!selected} onClick={deleteSelected}>
                  删除
                </button>

                <span className="tool-gap" aria-hidden="true" />

                <Popover
                  align="left"
                  trigger={({ open, toggle }) => (
                    <button type="button" className="btn-text accent" aria-expanded={open} onClick={toggle}>
                      + 布放 ▾
                    </button>
                  )}
                >
                  {({ close }) => (
                    <>
                      <div className="pop-title">点击布放或拖入平面图</div>
                      <div className="place-list">
                        {activeTemplates.map((t) => (
                          <button
                            key={t.id}
                            type="button"
                            className="place-item"
                            draggable
                            title={`拖放${t.name}`}
                            onDragStart={(event) => event.dataTransfer.setData('application/homeai-type', t.id)}
                            onDragEnd={() => close()}
                            onClick={() => {
                              space.add(t);
                              close();
                            }}
                          >
                            <span className="place-item-main">
                              <img src={t.imagePath || '/assets/generic.svg'} alt="" />
                              <span>{t.name}</span>
                            </span>
                            <span className="place-item-cat">{t.category}</span>
                          </button>
                        ))}
                      </div>
                    </>
                  )}
                </Popover>

                <InfoTip text="20cm 网格吸附 · 15cm 端点捕捉 · 拖动结束后自动保存；画墙点击两端点，绘制房间点击对角点" />
              </div>

              <button
                type="button"
                disabled={!space.dirty || space.saving || space.conflict}
                onClick={space.save}
              >
                保存空间
              </button>
            </div>
          )}

          <svg
            ref={svg}
            className="editor-canvas"
            data-testid="editor-canvas"
            viewBox={`${viewport.x} ${viewport.y} ${viewport.w} ${viewport.h}`}
            aria-label="家庭平面图"
            onPointerDown={canvasDown}
            onPointerMove={move}
            onPointerUp={finish}
            onPointerCancel={cancel}
            onLostPointerCapture={cancel}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              if (!admin) return;
              const template = space.templates.find(
                (t) => t.id === event.dataTransfer.getData('application/homeai-type'),
              );
              if (template) {
                const at = snapPoint(point(event), document);
                space.add(template, at.xCm, at.yCm);
              }
            }}
          >
            <defs>
              <pattern id="fp-dots" width="20" height="20" patternUnits="userSpaceOnUse">
                <circle cx="10" cy="10" r="0.8" fill="#d7e0e8" />
              </pattern>
            </defs>
            <rect width={document.widthCm} height={document.heightCm} fill="url(#fp-dots)" />

            {document.rooms.map((room) => (
              <g
                key={room.id}
                transform={translation('rooms', room)}
                onPointerDown={(event) => start(event, 'rooms', room)}
              >
                <rect
                  className={`fp-room ${space.selected?.id === room.id ? 'selected' : ''}`}
                  x={room.xCm - room.widthCm / 2}
                  y={room.yCm - room.depthCm / 2}
                  width={room.widthCm}
                  height={room.depthCm}
                />
                <text
                  className="fp-room-name"
                  x={room.xCm}
                  y={room.yCm - room.depthCm / 2 + 30}
                  textAnchor="middle"
                  pointerEvents="none"
                >
                  {room.name}
                </text>
              </g>
            ))}

            {document.walls.map((wall) => (
              <g
                key={wall.id}
                transform={translation('walls', wall)}
                role="button"
                tabIndex={0}
                aria-label="选择墙体"
                onPointerDown={(event) => start(event, 'walls', wall)}
                onKeyDown={(event) => event.key === 'Enter' && space.select('walls', wall.id)}
              >
                <line
                  className={`fp-wall ${space.selected?.id === wall.id ? 'selected' : ''}`}
                  x1={wall.start.xCm}
                  y1={wall.start.yCm}
                  x2={wall.end.xCm}
                  y2={wall.end.yCm}
                  stroke={space.selected?.id === wall.id ? '#3b556e' : '#596978'}
                  strokeWidth={wall.thicknessCm}
                />
                <circle cx={wall.start.xCm} cy={wall.start.yCm} r="4.5" fill="#3b556e" />
                <circle cx={wall.end.xCm} cy={wall.end.yCm} r="4.5" fill="#3b556e" />
              </g>
            ))}

            {document.objects.map((item) => {
              const projection = devices.furniture.find((obj) => obj.id === item.id);
              const device = devices.devices[projection?.deviceId];
              const template = space.templates.find((t) => t.id === item.typeId);
              const primary =
                devices.types[device?.deviceTypeId]?.capabilities.find((cap) => cap.dataType === 'boolean')?.key ??
                Object.keys(device?.state || {})[0];
              const isSelected = space.selected?.id === item.id;
              const isOffline = Boolean(device && (!device.online || device.stale || device.archived));
              const isActive = Boolean(device && !isOffline && device.state[primary]);
              const isLight = template?.category === 'lighting';
              const dotClass = isOffline
                ? 'fp-dot offline'
                : isActive
                  ? isLight
                    ? 'fp-dot active-light'
                    : 'fp-dot active'
                  : 'fp-dot';
              const rad = ((item.rotationDeg || 0) * Math.PI) / 180;
              const cos = Math.abs(Math.cos(rad));
              const sin = Math.abs(Math.sin(rad));
              const effW = item.widthCm * cos + item.depthCm * sin;
              const effH = item.widthCm * sin + item.depthCm * cos;
              const iconSpan = Math.min(item.widthCm, item.depthCm);
              const haloPad = Math.max(6, Math.min(iconSpan * 0.12, 10));
              const haloSize = iconSpan + haloPad * 2;
              const haloRx = iconSpan * 0.125 + haloPad * 0.85;
              const dotOffset = iconSpan / 2;
              const hitW = Math.max(effW, 90);

              return (
                <g
                  key={item.id}
                  className={`fp-item ${isSelected ? 'selected' : ''}`}
                  data-object-id={item.id}
                  onPointerDown={(event) => start(event, 'objects', item)}
                  onClick={() => space.select('objects', item.id)}
                  tabIndex={0}
                  role="button"
                  aria-label={`选择${item.name}`}
                  onKeyDown={(event) => event.key === 'Enter' && space.select('objects', item.id)}
                  transform={translation('objects', item)}
                >
                  <rect
                    x={-hitW / 2}
                    y={-effH / 2}
                    width={hitW}
                    height={effH + 50}
                    fill="transparent"
                  />
                  <g transform={item.rotationDeg ? `rotate(${item.rotationDeg})` : undefined}>
                    <rect
                      className={`fp-halo ${isSelected ? 'selected' : ''}`}
                      x={-haloSize / 2}
                      y={-haloSize / 2}
                      width={haloSize}
                      height={haloSize}
                      rx={haloRx}
                    />
                    <image
                      href={template?.imagePath || '/assets/generic.svg'}
                      x={-item.widthCm / 2}
                      y={-item.depthCm / 2}
                      width={item.widthCm}
                      height={item.depthCm}
                      pointerEvents="none"
                    />
                  </g>
                  {device && (
                    <circle
                      className={dotClass}
                      cx={dotOffset + 2}
                      cy={-dotOffset + 2}
                      r="5"
                      pointerEvents="none"
                    />
                  )}
                  <text className="fp-label" y={effH / 2 + 20} textAnchor="middle" pointerEvents="none">
                    {item.name}
                  </text>
                  <text
                    className="fp-state"
                    data-testid={device?.id === devices.selectedId ? 'floor-power' : undefined}
                    y={effH / 2 + 38}
                    textAnchor="middle"
                    pointerEvents="none"
                  >
                    {device ? `${device.online && !device.stale ? '' : '离线 / '}${showValue(device.state[primary])}` : '家具'}
                  </text>
                </g>
              );
            })}

            {anchor && drawingEnd && tool === 'wall' && (
              <line
                x1={anchor.xCm}
                y1={anchor.yCm}
                x2={drawingEnd.xCm}
                y2={drawingEnd.yCm}
                stroke="#3b556e"
                strokeWidth="4"
                strokeDasharray="8 5"
                pointerEvents="none"
              />
            )}

            {anchor && drawingEnd && tool === 'room' && (
              <rect
                x={Math.min(anchor.xCm, drawingEnd.xCm)}
                y={Math.min(anchor.yCm, drawingEnd.yCm)}
                width={Math.abs(drawingEnd.xCm - anchor.xCm)}
                height={Math.abs(drawingEnd.yCm - anchor.yCm)}
                fill="rgba(59, 85, 110, 0.06)"
                stroke="#3b556e"
                strokeWidth="2.5"
                strokeDasharray="8 5"
                pointerEvents="none"
              />
            )}
          </svg>

          <div className="canvas-zoom-bar">
            <button
              type="button"
              className="btn-text muted"
              aria-pressed={tool === 'pan'}
              onClick={() => {
                setTool(tool === 'pan' ? 'select' : 'pan');
                setAnchor(null);
                setDrawingEnd(null);
              }}
            >
              平移
            </button>
            <button type="button" className="btn-text muted" aria-label="缩小" onClick={() => zoom(1.25)}>
              缩小
            </button>
            <button type="button" className="btn-text muted" aria-label="放大" onClick={() => zoom(0.8)}>
              放大
            </button>
            <button type="button" className="btn-text muted" onClick={() => setView(null)}>
              全图
            </button>
          </div>
        </>
      )}

      {space.error && (
        <div role="alert" className="inline-alert editor-alert">
          <span>{space.error}</span>
          {space.conflict ? (
            <button
              type="button"
              className="btn-text accent"
              onClick={() => window.confirm('放弃本地草稿并读取服务器版本？') && space.load(true)}
            >
              重新加载服务器版本
            </button>
          ) : (
            <button
              type="button"
              className="btn-text accent"
              onClick={() => (document ? space.save() : space.load())}
            >
              重试
            </button>
          )}
          <button
            type="button"
            className="btn-text muted"
            disabled={!document}
            onClick={() => exportDraft(document)}
          >
            导出本地草稿
          </button>
        </div>
      )}

      {space.notice && (
        <p className="muted editor-notice" role="status">
          {space.notice}
        </p>
      )}

      {document && (
        <>
          <StateSummary device={devices.devices[devices.selectedId]} testId="floor-confirmed" />
          {!document.objects.length && <p className="muted empty-note">暂无物品，从类型库布放家具。</p>}
          {showProperties && admin && (
            <>
              <div className="module-divider" />
              <Properties />
            </>
          )}
        </>
      )}
    </>
  );
}
