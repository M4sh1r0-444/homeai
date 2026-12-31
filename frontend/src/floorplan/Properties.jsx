import { useSpace } from '../stores/spaceStore';
import { useDevices } from '../stores/deviceStore';
import { InfoTip } from '../components/InfoTip';

const FIELD_LABELS = {
  xCm: 'X 坐标 (cm)',
  yCm: 'Y 坐标 (cm)',
  widthCm: '宽度 (cm)',
  depthCm: '深度 (cm)',
  heightCm: '高度 (cm)',
  rotationDeg: '旋转 (°)',
  thicknessCm: '墙厚 (cm)',
};

export function deleteSelected() {
  const space = useSpace.getState();
  const selected = space.selected;
  if (!selected) return;
  const projection = useDevices.getState().furniture.find((item) => item.id === selected.id);
  const message =
    selected.group === 'rooms'
      ? '删除房间会重新计算物品归属，保留家具。'
      : projection?.deviceId
        ? '删除会归档关联设备并保留历史。未发送的关联动作将取消，场景和自动化绑定可能需要重新配置。已保存删除的撤销将创建新实例。'
        : '删除选中对象？';
  if (window.confirm(message)) space.remove();
}

export function Properties() {
  const space = useSpace();
  const furniture = useDevices((state) => state.furniture);
  const selected = space.selected && space.document?.[space.selected.group].find((obj) => obj.id === space.selected.id);

  if (!selected) return <p className="muted">选择房间、墙或物品查看属性。</p>;

  const group = space.selected.group;
  const template = space.templates.find((item) => item.id === selected.typeId);
  const change = (patch) => space.update(group, selected.id, patch);
  const keys =
    group === 'walls'
      ? ['thicknessCm', 'heightCm']
      : group === 'rooms'
        ? ['xCm', 'yCm', 'widthCm', 'depthCm']
        : ['xCm', 'yCm', 'widthCm', 'depthCm', 'heightCm', 'rotationDeg'];
  const assignedRoom =
    group === 'objects'
      ? space.document.rooms.find((r) => r.id === furniture.find((f) => f.id === selected.id)?.roomId)?.name
      : null;

  return (
    <div className="object-properties">
      {group !== 'walls' && (
        <label className="prop-full">
          名称
          <input
            aria-label="物品名称"
            maxLength={100}
            value={selected.name}
            onChange={(event) => change({ name: event.target.value })}
          />
        </label>
      )}

      {keys.map((key) => (
        <label key={key}>
          {FIELD_LABELS[key]}
          <input
            aria-label={key}
            type="number"
            step="any"
            value={selected[key]}
            onChange={(event) =>
              change({
                [key]:
                  key === 'rotationDeg'
                    ? ((Number(event.target.value) % 360) + 360) % 360
                    : Number(event.target.value),
              })
            }
          />
        </label>
      ))}

      {group === 'walls' &&
        ['start', 'end'].flatMap((end) =>
          ['xCm', 'yCm'].map((key) => (
            <label key={end + key}>
              {end === 'start' ? '起点' : '终点'} {key === 'xCm' ? 'X' : 'Y'} (cm)
              <input
                type="number"
                step="any"
                aria-label={`${end}.${key}`}
                value={selected[end][key]}
                onChange={(e) => change({ [end]: { ...selected[end], [key]: Number(e.target.value) } })}
              />
            </label>
          )),
        )}

      {group === 'objects' && (
        <>
          <label className="prop-full">
            移动到房间
            <select
              aria-label="移动到房间"
              value=""
              onChange={(e) => space.moveToRoom(selected.id, e.target.value)}
            >
              <option value="">选择房间中心…</option>
              {space.document.rooms.map((room) => (
                <option key={room.id} value={room.id}>
                  {room.name}
                </option>
              ))}
            </select>
          </label>

          <div className="prop-room-meta">
            <span className="muted">所属房间：{assignedRoom || '未分配'}</span>
            <InfoTip text="所属房间由服务端在保存后按图元中心点自动计算" />
          </div>

          {template?.attributeDefinitions.map((cap) =>
            cap.dataType === 'boolean' ? (
              <label key={cap.key} className="prop-check">
                <input
                  type="checkbox"
                  checked={selected.attributes[cap.key] ?? cap.defaultValue}
                  onChange={(e) => change({ attributes: { ...selected.attributes, [cap.key]: e.target.checked } })}
                />
                {cap.label}
              </label>
            ) : cap.dataType === 'enum' ? (
              <label key={cap.key}>
                {cap.label}
                <select
                  aria-label={`静态${cap.label}`}
                  value={selected.attributes[cap.key] ?? cap.defaultValue}
                  onChange={(e) => change({ attributes: { ...selected.attributes, [cap.key]: e.target.value } })}
                >
                  {cap.options.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </label>
            ) : (
              <label key={cap.key}>
                {cap.label}
                <input
                  type="number"
                  min={cap.min}
                  max={cap.max}
                  step={cap.step}
                  value={selected.attributes[cap.key] ?? cap.defaultValue}
                  onChange={(e) =>
                    change({ attributes: { ...selected.attributes, [cap.key]: Number(e.target.value) } })
                  }
                />
              </label>
            ),
          )}
        </>
      )}

      <div className="prop-actions">
        <button type="button" className="btn-text danger" onClick={deleteSelected}>
          删除选中
        </button>
      </div>
    </div>
  );
}
