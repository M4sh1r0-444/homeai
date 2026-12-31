import { useEffect, useState } from 'react';
import { automationApi as api } from '../api/automation';
import { useAuth } from '../stores/authStore';
import { useDevices } from '../stores/deviceStore';
import { useSpace } from '../stores/spaceStore';
import { InfoTip } from '../components/InfoTip';
import { AIConfigPanel } from '../components/AIConfigPanel';
import { AIPermissionsPanel } from '../components/AIPermissionsPanel';

const labels = {
  summerMonths: '夏季月份',
  winterMonths: '冬季月份',
  outdoorSummer: '室外夏季阈值 ℃',
  outdoorWinter: '室外冬季阈值 ℃',
  transitionLow: '过渡季下界 ℃',
  transitionHigh: '过渡季上界 ℃',
  summerBase: '夏季基础温度 ℃',
  winterBase: '冬季基础温度 ℃',
  summerOutdoorRef: '夏季室外参考 ℃',
  summerIndoorRef: '夏季室内参考 ℃',
  winterOutdoorRef: '冬季室外参考 ℃',
  winterIndoorRef: '冬季室内参考 ℃',
  humidityRef: '湿度参考 %',
  humidityCoefficient: '湿度修正系数',
  outdoorCoefficient: '室外温度系数',
  indoorCoefficient: '室内温度系数',
  hysteresisC: '温控滞回 ℃',
  minimumCycleSimSeconds: '最短启停 仿真秒',
  manualLeaseSeconds: '手动接管 真实秒',
  sceneLeaseSeconds: '场景默认接管 真实秒',
  sleepLeaseSeconds: '睡眠默认接管 真实秒',
  lightOnLux: '自动开灯阈值 lx',
  lightOffLux: '充足光照阈值 lx',
  dehumidifyOn: '除湿开启 %',
  dehumidifyOff: '除湿结束 %',
  absenceSimSeconds: '无人节能 仿真秒',
};

const TABS = [
  ['season', '季节与温度'],
  ['thermal', '温控系数与滞回'],
  ['lease', '接管与光照优先级'],
  ['bindings', '房间绑定'],
  ['ai', '大模型配置'],
  ['permissions', '助手权限'],
];

const TAB_KEYS = {
  season: [
    'summerMonths',
    'winterMonths',
    'outdoorSummer',
    'outdoorWinter',
    'transitionLow',
    'transitionHigh',
    'summerBase',
    'winterBase',
    'summerOutdoorRef',
    'summerIndoorRef',
    'winterOutdoorRef',
    'winterIndoorRef',
  ],
  thermal: [
    'humidityRef',
    'humidityCoefficient',
    'outdoorCoefficient',
    'indoorCoefficient',
    'hysteresisC',
    'minimumCycleSimSeconds',
    'dehumidifyOn',
    'dehumidifyOff',
  ],
  lease: [
    'manualLeaseSeconds',
    'sceneLeaseSeconds',
    'sleepLeaseSeconds',
    'lightOnLux',
    'lightOffLux',
    'absenceSimSeconds',
  ],
};

const PRIORITY_LABELS = {
  safety: '安全',
  comfort: '舒适',
  energy: '节能',
  convenience: '便利',
};

const metricLabels = {
  temperature: '室温传感器',
  humidity: '湿度传感器',
  illuminance: '环境光传感器',
  presence: '人体传感器',
};

const blank = (roomId) => ({
  roomId,
  lights: [],
  hvac: null,
  curtain: null,
  sensors: { temperature: null, humidity: null, illuminance: null, presence: null },
});

function strategyValues(draft) {
  const values = { ...draft };
  for (const key of Object.keys(labels)) {
    const value = draft[key];
    if (key.endsWith('Months')) {
      if (!/^\s*\d+(?:\s*[,，]\s*\d+)*\s*$/.test(String(value))) {
        throw new Error(labels[key] + '请用逗号分隔月份');
      }
      values[key] = String(value).split(/[,，]/).map(Number);
    } else {
      values[key] = Number(value);
    }
  }
  return values;
}

function modesFor(capability) {
  const values = capability?.options || [];
  const defaultValue = (key) => (values.includes(key) ? key : '');
  return {
    modeKey: capability?.key || '',
    coolValue: defaultValue('cool'),
    heatValue: defaultValue('heat'),
    dryValue: defaultValue('dry'),
  };
}

export function SettingsPage({ initialTab = null, onTabConsumed }) {
  const admin = useAuth((s) => s.user.role === 'admin');
  const devices = useDevices((s) => s.devices);
  const types = useDevices((s) => s.types);
  const rooms = useSpace((s) => s.document?.rooms || []);
  const [tab, setTab] = useState(initialTab || 'season');
  const [settings, setSettings] = useState(null);
  const [bindings, setBindings] = useState(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [area, setArea] = useState('load');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (initialTab) {
      setTab(initialTab);
      onTabConsumed?.();
    }
  }, [initialTab, onTabConsumed]);

  async function load() {
    setArea('load');
    setError('');
    setNote('');
    setBusy(true);
    try {
      const [s, b] = await Promise.all([
        api.read('/settings/strategy'),
        api.read('/automation-bindings'),
      ]);
      setSettings(s);
      setBindings(b);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function save(kind) {
    setArea(kind);
    setBusy(true);
    setError('');
    setNote('');
    try {
      if (kind === 'settings') {
        const result = await api.write(
          '/settings/strategy',
          { expectedVersion: settings.version, values: strategyValues(settings.values) },
          'PUT',
        );
        setSettings(result);
        setNote(`策略设置已保存 v${result.version}，下轮求值生效。`);
      } else {
        const result = await api.write(
          '/automation-bindings',
          { expectedVersion: bindings.version, rooms: bindings.rooms },
          'PUT',
        );
        setBindings(result);
        setNote(`语义绑定已保存 v${result.version}，变更房间将等待新读数。`);
      }
    } catch (e) {
      setError(e.message + '；草稿保留，可重新读取服务器配置。');
    } finally {
      setBusy(false);
    }
  }

  function updateRoom(roomId, change) {
    setBindings((b) => ({
      ...b,
      rooms: b.rooms.map((r) => (r.roomId === roomId ? { ...r, ...change } : r)),
    }));
  }

  function available(roomId) {
    return Object.values(devices).filter((d) => !d.archived && d.roomId === roomId);
  }

  function caps(id, kind, writable, unit) {
    return (types[devices[id]?.deviceTypeId]?.capabilities || []).filter(
      (c) => c.dataType === kind && c.writable === writable && (!unit || c.unit === unit),
    );
  }

  function select(label, value, options, onChange) {
    return (
      <label>
        {label}
        <select
          aria-label={label}
          disabled={!admin || busy}
          value={value || ''}
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">未绑定</option>
          {value && !options.some(([id]) => id === value) && (
            <option disabled value={value}>
              已失效，请重新选择
            </option>
          )}
          {options.map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </label>
    );
  }

  const message = error ? (
    <p role="alert" className="error">
      {error}
    </p>
  ) : note ? (
    <p className="save-note" role="status">
      {note}
    </p>
  ) : null;

  const change = (key, value) =>
    setSettings((s) => ({ ...s, values: { ...s.values, [key]: value } }));

  return (
    <div className="automation-page settings-page">
      <section className="surface">
        <h2 className="sr-only">策略设置与语义绑定</h2>
        <div className="block-head" style={{ alignItems: 'center' }}>
          <div className="tabs-open" role="tablist" aria-label="策略配置分组" style={{ margin: 0 }}>
            {TABS.map(([id, title]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                className={`btn-text ${tab === id ? 'active' : ''}`}
                onClick={() => setTab(id)}
              >
                {title}
              </button>
            ))}
          </div>
          <div className="block-title">
            {settings && (
              <span className="muted">
                策略 v{settings.version}
                {bindings ? ` · 绑定 v${bindings.version}` : ''}
              </span>
            )}
            <button type="button" className="btn-text muted" disabled={busy} onClick={load}>
              重新读取服务器配置
            </button>
          </div>
        </div>

        {!admin && tab !== 'ai' && tab !== 'permissions' && (
          <p className="muted">
            家庭成员可查看策略与绑定配置；修改需要管理员。可在「大模型配置」与「助手权限」查看个人可用权限。
          </p>
        )}
        {area === 'load' && tab !== 'ai' && tab !== 'permissions' && message}

        {tab === 'ai' && <AIConfigPanel />}

        {tab === 'permissions' && <AIPermissionsPanel />}

        {tab !== 'bindings' && tab !== 'ai' && tab !== 'permissions' && settings && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              save('settings');
            }}
          >
            <div className="settings-grid">
              {TAB_KEYS[tab].map((key) => {
                const label = labels[key];
                return (
                  <label key={key}>
                    {label}
                    <input
                      aria-label={label}
                      disabled={!admin || busy}
                      required
                      type={key.endsWith('Months') ? 'text' : 'number'}
                      step="any"
                      value={
                        Array.isArray(settings.values[key])
                          ? settings.values[key].join(',')
                          : settings.values[key]
                      }
                      onChange={(e) => change(key, e.target.value)}
                    />
                  </label>
                );
              })}

              {tab === 'lease' &&
                Object.entries(PRIORITY_LABELS).map(([key, label]) => (
                  <label key={key}>
                    环境{label}优先级
                    <input
                      aria-label={`环境${label}优先级`}
                      disabled={!admin || busy}
                      type="number"
                      min="0"
                      max="100"
                      value={settings.values.rulePriorities[key]}
                      onChange={(e) =>
                        change('rulePriorities', {
                          ...settings.values.rulePriorities,
                          [key]: Number(e.target.value),
                        })
                      }
                    />
                  </label>
                ))}
            </div>

            <div className="settings-actions">
              {admin && (
                <button type="submit" disabled={busy}>
                  保存策略设置
                </button>
              )}
              {area === 'settings' && message}
            </div>
          </form>
        )}

        {tab === 'bindings' && bindings && (
          <div className="bindings-panel">
            <div className="sub-head">
              <div className="block-title">
                <h3>房间设备与传感器绑定</h3>
                <InfoTip text="按能力与单位选择。缺少传感器会暂停依赖规则；移动或删除设备后须重新确认绑定。仅变更或重新确认的房间会使旧延时与旧持续控制器失效。" />
              </div>
            </div>

            {bindings.issues.map((i) => (
              <p role="alert" className="error" key={i.roomId}>
                {rooms.find((r) => r.id === i.roomId)?.name || i.roomId}
                ：绑定已失效，请核对设备归属后重新保存。
              </p>
            ))}

            <div className="binding-rooms">
              {rooms.map((room) => {
                const b = bindings.rooms.find((r) => r.roomId === room.id);
                const ds = available(room.id);
                const missingSensors = b
                  ? Object.entries(b.sensors)
                      .filter(([, v]) => !v)
                      .map(([k]) => metricLabels[k])
                      .join('、') || '无'
                  : '';

                return (
                  <article className="binding-room" key={room.id}>
                    <div className="binding-room-head">
                      <div className="block-title">
                        <h3>{room.name}</h3>
                        {b && (
                          <span className="muted">
                            灯 {b.lights.length} 台 · 缺少绑定：{missingSensors}
                          </span>
                        )}
                      </div>
                      {!b ? (
                        <button
                          type="button"
                          className="btn-text accent"
                          disabled={!admin}
                          onClick={() =>
                            setBindings((x) => ({ ...x, rooms: [...x.rooms, blank(room.id)] }))
                          }
                        >
                          配置{room.name}绑定
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn-text danger"
                          disabled={!admin || busy}
                          onClick={() =>
                            setBindings((x) => ({
                              ...x,
                              rooms: x.rooms.filter((r) => r.roomId !== room.id),
                            }))
                          }
                        >
                          移除{room.name}绑定
                        </button>
                      )}
                    </div>

                    {b && (
                      <>
                        <div className="settings-grid">
                          {Object.entries(metricLabels).map(([metric, label]) => {
                            const kind = metric === 'presence' ? 'boolean' : 'number';
                            const unit = { temperature: '℃', humidity: '%', illuminance: 'lx' }[
                              metric
                            ];
                            const options = ds.flatMap((d) =>
                              caps(d.id, kind, false, unit).map((c) => [
                                `${d.id}/${c.key}`,
                                `${d.name} · ${c.label}`,
                              ]),
                            );
                            const ref = b.sensors[metric];
                            return (
                              <div key={metric}>
                                {select(
                                  `${room.name}${label}`,
                                  ref ? `${ref.deviceId}/${ref.capability}` : '',
                                  options,
                                  (value) => {
                                    const [deviceId, capability] = value.split('/');
                                    updateRoom(room.id, {
                                      sensors: {
                                        ...b.sensors,
                                        [metric]: value ? { deviceId, capability } : null,
                                      },
                                    });
                                  },
                                )}
                              </div>
                            );
                          })}
                          {select(
                            `${room.name}空调`,
                            b.hvac?.deviceId,
                            ds
                              .filter(
                                (d) =>
                                  caps(d.id, 'boolean', true).length &&
                                  caps(d.id, 'enum', true).some((c) => c.options.length >= 3) &&
                                  caps(d.id, 'number', true, '℃').length,
                              )
                              .map((d) => [d.id, d.name]),
                            (id) => {
                              const modes = id
                                ? caps(id, 'enum', true).find((c) => c.options.length >= 3)
                                : null;
                              updateRoom(room.id, {
                                hvac: id
                                  ? {
                                      deviceId: id,
                                      powerKey: caps(id, 'boolean', true)[0].key,
                                      targetKey: caps(id, 'number', true, '℃')[0].key,
                                      ...modesFor(modes),
                                    }
                                  : null,
                              });
                            },
                          )}
                          {b.hvac && (
                            <>
                              {select(
                                `${room.name}空调开关能力`,
                                b.hvac.powerKey,
                                caps(b.hvac.deviceId, 'boolean', true).map((c) => [c.key, c.label]),
                                (key) => updateRoom(room.id, { hvac: { ...b.hvac, powerKey: key } }),
                              )}
                              {select(
                                `${room.name}空调目标能力`,
                                b.hvac.targetKey,
                                caps(b.hvac.deviceId, 'number', true, '℃').map((c) => [
                                  c.key,
                                  c.label,
                                ]),
                                (key) =>
                                  updateRoom(room.id, { hvac: { ...b.hvac, targetKey: key } }),
                              )}
                              {select(
                                `${room.name}空调模式能力`,
                                b.hvac.modeKey,
                                caps(b.hvac.deviceId, 'enum', true)
                                  .filter((c) => c.options.length >= 3)
                                  .map((c) => [c.key, c.label]),
                                (key) =>
                                  updateRoom(room.id, {
                                    hvac: {
                                      ...b.hvac,
                                      ...modesFor(
                                        caps(b.hvac.deviceId, 'enum', true).find(
                                          (c) => c.key === key,
                                        ),
                                      ),
                                    },
                                  }),
                              )}
                              {[
                                ['coolValue', '制冷'],
                                ['heatValue', '制热'],
                                ['dryValue', '除湿'],
                              ].map(([key, label]) => (
                                <div key={key}>
                                  {select(
                                    `${room.name}${label}模式值`,
                                    b.hvac[key],
                                    (
                                      types[
                                        devices[b.hvac.deviceId]?.deviceTypeId
                                      ]?.capabilities.find((c) => c.key === b.hvac.modeKey)
                                        ?.options || []
                                    ).map((v) => [v, v]),
                                    (v) => updateRoom(room.id, { hvac: { ...b.hvac, [key]: v } }),
                                  )}
                                </div>
                              ))}
                            </>
                          )}
                          {select(
                            `${room.name}窗帘`,
                            b.curtain ? `${b.curtain.deviceId}/${b.curtain.positionKey}` : '',
                            ds.flatMap((d) =>
                              caps(d.id, 'number', true, '%')
                                .filter((c) => c.min <= 0 && c.max >= 100)
                                .map((c) => [`${d.id}/${c.key}`, `${d.name} · ${c.label}`]),
                            ),
                            (value) => {
                              const [deviceId, positionKey] = value.split('/');
                              updateRoom(room.id, {
                                curtain: value ? { deviceId, positionKey } : null,
                              });
                            },
                          )}
                        </div>

                        <div
                          className="binding-lights-group"
                          role="group"
                          aria-label={`${room.name}受管照明（可多选）`}
                        >
                          <div className="binding-lights-title">{room.name}受管照明（可多选）</div>
                          {b.lights
                            .filter(
                              (r) =>
                                !ds.some(
                                  (d) =>
                                    d.id === r.deviceId &&
                                    caps(d.id, 'boolean', true).some((c) => c.key === r.powerKey),
                                ),
                            )
                            .map((r) => (
                              <div className="binding-invalid-row" key={r.deviceId}>
                                <span className="muted">
                                  已失效 · {devices[r.deviceId]?.name || r.deviceId}
                                </span>
                                <button
                                  type="button"
                                  className="btn-text danger"
                                  disabled={!admin || busy}
                                  onClick={() =>
                                    updateRoom(room.id, {
                                      lights: b.lights.filter((l) => l.deviceId !== r.deviceId),
                                    })
                                  }
                                >
                                  移除失效照明
                                </button>
                              </div>
                            ))}
                          <div className="binding-lights-list">
                            {ds
                              .filter(
                                (d) =>
                                  (d.id !== b.hvac?.deviceId && d.id !== b.curtain?.deviceId) ||
                                  b.lights.some((l) => l.deviceId === d.id),
                              )
                              .flatMap((d) =>
                                caps(d.id, 'boolean', true).map((c) => {
                                  const ref = { deviceId: d.id, powerKey: c.key };
                                  const checked = b.lights.some(
                                    (r) => r.deviceId === d.id && r.powerKey === c.key,
                                  );
                                  return (
                                    <label key={`${d.id}/${c.key}`} className="binding-light">
                                      <input
                                        type="checkbox"
                                        disabled={!admin || busy}
                                        checked={checked}
                                        onChange={() =>
                                          updateRoom(room.id, {
                                            lights: checked
                                              ? b.lights.filter((r) => r.deviceId !== d.id)
                                              : [
                                                  ...b.lights.filter((r) => r.deviceId !== d.id),
                                                  ref,
                                                ],
                                          })
                                        }
                                      />
                                      <span>
                                        {d.name} · {c.label}
                                      </span>
                                    </label>
                                  );
                                }),
                              )}
                          </div>
                        </div>
                      </>
                    )}
                  </article>
                );
              })}
            </div>

            {bindings.rooms
              .filter((b) => !rooms.some((r) => r.id === b.roomId))
              .map((b) => (
                <div className="binding-invalid-row" key={b.roomId}>
                  <span className="muted">房间已删除：{b.roomId}</span>
                  <button
                    type="button"
                    className="btn-text danger"
                    disabled={!admin || busy}
                    onClick={() =>
                      setBindings((x) => ({
                        ...x,
                        rooms: x.rooms.filter((r) => r.roomId !== b.roomId),
                      }))
                    }
                  >
                    移除失效房间绑定
                  </button>
                </div>
              ))}

            <div className="settings-actions">
              {admin && (
                <button type="button" disabled={busy} onClick={() => save('bindings')}>
                  保存语义绑定
                </button>
              )}
              {area === 'bindings' && message}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
