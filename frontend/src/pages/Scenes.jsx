import { useEffect, useState } from 'react';
import { automationApi as api } from '../api/automation';
import { useAuth } from '../stores/authStore';
import { useDevices } from '../stores/deviceStore';
import { useSpace } from '../stores/spaceStore';
import { InfoTip } from '../components/InfoTip';
import { formatValue } from '../formatValue';

const statusText = {
  pending: '等待',
  running: '执行中',
  sent: '已发送',
  success: '成功',
  failed: '失败',
  timeout: '超时',
  skipped: '跳过',
  cancelled: '已取消',
  partial: '部分成功',
};

const reasonText = {
  literal: '能力设值',
  hold: '滞回区间保持',
  minimum_interval: '启停间隔保护',
  natural_ventilation: '建议自然通风',
  start_threshold: '达到开机阈值',
  stop_threshold: '达到关机阈值',
  target_changed: '动态目标更新',
  expired: '延时已过期',
  lease_expired: '接管已到期',
  binding_changed: '房间绑定已变更',
  spatial_changed: '设备归属已变化',
  binding_invalid: '房间绑定已失效',
  superseded: '已被新操作替代',
  manual_override: '手动接管中',
  invalid_readings: '必要读数无效',
  simulation_paused: '仿真已暂停',
  device_offline: '设备离线',
  device_archived: '设备已归档',
  user_cancelled: '用户取消',
  away_someone_home: '离家检测到有人',
  away_presence_unknown: '全屋人体读数不完整',
  condition_not_met: '条件不满足',
  condition_sensor_invalid: '条件读数无效',
  incompatible_target_range: '设备范围没有合法目标',
  ACK_TIMEOUT: '确认超时',
  DEVICE_REJECTED: '设备拒绝',
  SUPERSEDED: '已被新操作替代',
};

const modeText = { home: '回家', away: '离家', sleep: '睡眠', custom: '自定义' };
const operatorText = { lt: '小于', lte: '小于等于', gt: '大于', gte: '大于等于', eq: '等于' };

const local = (t) =>
  new Date(t).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

const blank = () => ({
  name: '观影模式',
  mode: 'custom',
  enabled: true,
  conditions: { all: [] },
  actions: [],
  leaseSeconds: 1800,
});

function statusTone(status) {
  if (status === 'success') return 'ok';
  if (status === 'failed' || status === 'timeout') return 'danger';
  if (status === 'partial' || status === 'running' || status === 'pending') return 'warn';
  return 'muted';
}

export function ScenesPage() {
  const admin = useAuth((s) => s.user.role === 'admin');
  const devices = useDevices((s) => s.devices);
  const types = useDevices((s) => s.types);
  const rooms = useSpace((s) => s.document?.rooms || []);
  const [scenes, setScenes] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [current, setCurrent] = useState(null);
  const [selected, setSelected] = useState('');
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const available = Object.values(devices).filter(
    (d) => !d.archived && types[d.deviceTypeId]?.capabilities.some((c) => c.writable),
  );

  useEffect(() => {
    let active = true;
    async function read() {
      try {
        const [s, first] = await Promise.all([
          api.all('/scenes'),
          api.read('/scene-executions?pageSize=20'),
        ]);
        const last = Math.max(1, Math.ceil(first.total / 20));
        const e = last === 1 ? first : await api.read('/scene-executions?pageSize=20&page=' + last);
        if (active) {
          setScenes(s);
          setExecutions(e.items.slice().reverse());
          setLoading(false);
        }
      } catch (e) {
        if (active) {
          setError(e.message);
          setLoading(false);
        }
      }
    }
    read();
    const timer = setInterval(read, 1500);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!selected) return;
    let active = true;
    async function read() {
      try {
        const result = await api.read('/scene-executions/' + selected);
        if (active) {
          setCurrent((old) => (!old || result.version >= old.version ? result : old));
        }
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    read();
    const timer = setInterval(read, 500);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [selected]);

  async function act(work) {
    setBusy(true);
    setError('');
    try {
      await work();
      setScenes(await api.all('/scenes'));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function addAction() {
    if (!available.length) {
      setError('请先布放可控设备');
      return;
    }
    const d = available[0];
    const cap = types[d.deviceTypeId].capabilities.find((c) => c.writable);
    setDraft({
      ...draft,
      actions: [
        ...draft.actions,
        {
          id: crypto.randomUUID(),
          deviceId: d.id,
          capability: cap.key,
          value: cap.defaultValue,
          delaySeconds: 0,
        },
      ],
    });
  }

  function changeAction(index, change) {
    setDraft({
      ...draft,
      actions: draft.actions.map((a, i) => (i === index ? { ...a, ...change } : a)),
    });
  }

  function chooseCapability(index, key) {
    const a = draft.actions[index];
    const cap = types[devices[a.deviceId]?.deviceTypeId]?.capabilities.find((c) => c.key === key);
    const base = { id: a.id, deviceId: a.deviceId, delaySeconds: a.delaySeconds };
    setDraft({
      ...draft,
      actions: draft.actions.map((v, i) =>
        i !== index
          ? v
          : key === 'thermal_comfort'
            ? { ...base, strategyRef: key }
            : { ...base, capability: key, value: cap.defaultValue },
      ),
    });
  }

  return (
    <div className="automation-page">
      <section className="surface">
        <h2 className="sr-only">配置化场景</h2>
        {admin && (
          <div className="block-head" style={{ justifyContent: 'flex-end', marginBottom: 8 }}>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                act(async () => {
                  const settings = await api.read('/settings/strategy');
                  setDraft({ ...blank(), leaseSeconds: settings.values.sceneLeaseSeconds });
                })
              }
            >
              新增场景
            </button>
          </div>
        )}

        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}

        {loading ? (
          <p className="muted">读取场景…</p>
        ) : !scenes.length ? (
          <p className="muted">暂无场景，请初始化演示配置或新增自定义场景。</p>
        ) : (
          <div className="scene-list">
            {scenes.map((scene) => {
              const running = executions.some(
                (e) =>
                  e.sceneId === scene.id &&
                  ['pending', 'running'].includes(e.id === current?.id ? current.status : e.status),
              );
              return (
                <article key={scene.id} className="scene-item">
                  <div className="scene-info">
                    <div className="scene-name">{scene.name}</div>
                    <div className="scene-meta">
                      <span>
                        {scene.actions.length} 个动作 · 接管 {scene.leaseSeconds}s · v{scene.version}
                      </span>
                      {!scene.enabled && <span className="scene-flag muted"> · 已禁用</span>}
                      {running && (
                        <>
                          <span className="scene-flag warn"> · 执行中</span>
                          <InfoTip
                            icon="ⓘ"
                            text="同场景执行中，请从下方执行记录查看进度；完成后可作为新意图重新触发。"
                          />
                        </>
                      )}
                    </div>
                  </div>

                  <div className="scene-controls">
                    {admin && scene.mode === 'custom' && (
                      <button
                        type="button"
                        className="btn-text danger"
                        aria-label={'删除' + scene.name}
                        disabled={busy}
                        onClick={() =>
                          act(() =>
                            api.remove('/scenes/' + scene.id + '?expectedVersion=' + scene.version),
                          )
                        }
                      >
                        删除
                      </button>
                    )}
                    {admin && (
                      <button
                        type="button"
                        className="btn-text"
                        aria-label={'编辑' + scene.name}
                        onClick={() => setDraft(structuredClone(scene))}
                      >
                        编辑
                      </button>
                    )}
                    <button
                      type="button"
                      className="scene-run-btn"
                      aria-label={'执行' + scene.name}
                      disabled={busy || running || !scene.enabled}
                      onClick={() =>
                        act(async () => {
                          const e = await api.write('/scenes/' + scene.id + '/executions', {
                            requestId: crypto.randomUUID(),
                          });
                          setCurrent(e);
                          setSelected(e.id);
                          setExecutions((old) => [e, ...old]);
                        })
                      }
                    >
                      执行
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {admin && draft && (
        <>
          <div className="module-divider" />
          <section className="surface scene-editor">
            <div className="block-head">
              <div className="block-title">
                <h2>场景编辑器</h2>
                <span className="muted">固定模式：{modeText[draft.mode]}</span>
              </div>
            </div>

            {draft.actions.some((a) => !devices[a.deviceId] || devices[a.deviceId].archived) && (
              <p role="alert" className="error">
                包含未关联或已归档的设备动作，请移除或重新选择；执行时不会控制归档设备。
              </p>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                act(async () => {
                  const { id, version, ...body } = draft;
                  await api.write(
                    id ? '/scenes/' + id : '/scenes',
                    id ? { ...body, expectedVersion: version } : body,
                    id ? 'PUT' : 'POST',
                  );
                  setDraft(null);
                });
              }}
            >
              <div className="inline-form editor-meta-row">
                <label>
                  场景名称
                  <input
                    aria-label="场景名称"
                    required
                    maxLength={100}
                    value={draft.name}
                    onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                  />
                </label>
                <label>
                  接管真实秒
                  <input
                    aria-label="接管真实秒"
                    type="number"
                    min={10}
                    max={43200}
                    value={draft.leaseSeconds}
                    onChange={(e) => setDraft({ ...draft, leaseSeconds: Number(e.target.value) })}
                  />
                </label>
                <button
                  type="button"
                  className="btn-text accent"
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const { values } = await api.read('/settings/strategy');
                      setDraft((d) => ({
                        ...d,
                        leaseSeconds:
                          d.mode === 'sleep' ? values.sleepLeaseSeconds : values.sceneLeaseSeconds,
                      }));
                    })
                  }
                >
                  使用策略默认时长
                </button>
                <label className="check-inline">
                  <input
                    type="checkbox"
                    checked={draft.enabled}
                    onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })}
                  />
                  <span>启用场景</span>
                </label>
              </div>

              <div className="editor-subblock">
                <div className="sub-head">
                  <h3>条件（全部满足）</h3>
                  <button
                    type="button"
                    className="btn-text accent"
                    disabled={!rooms.length}
                    onClick={() =>
                      setDraft({
                        ...draft,
                        conditions: {
                          all: [
                            ...draft.conditions.all,
                            { kind: 'presence', roomId: rooms[0].id, equals: false },
                          ],
                        },
                      })
                    }
                  >
                    添加条件
                  </button>
                </div>

                {draft.conditions.all.length > 0 && (
                  <div className="editor-rows">
                    {draft.conditions.all.map((c, i) => (
                      <div className="editor-row" key={i}>
                        <label>
                          条件房间
                          <select
                            aria-label={'条件房间' + (i + 1)}
                            value={c.roomId}
                            onChange={(e) =>
                              setDraft({
                                ...draft,
                                conditions: {
                                  all: draft.conditions.all.map((v, n) =>
                                    n === i ? { ...v, roomId: e.target.value } : v,
                                  ),
                                },
                              })
                            }
                          >
                            {rooms.map((r) => (
                              <option key={r.id} value={r.id}>
                                {r.name}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          条件指标
                          <select
                            aria-label={'条件指标' + (i + 1)}
                            value={c.kind === 'presence' ? 'presence' : c.metric}
                            onChange={(e) =>
                              setDraft({
                                ...draft,
                                conditions: {
                                  all: draft.conditions.all.map((v, n) =>
                                    n !== i
                                      ? v
                                      : e.target.value === 'presence'
                                        ? { kind: 'presence', roomId: c.roomId, equals: false }
                                        : {
                                            kind: 'env',
                                            roomId: c.roomId,
                                            metric: e.target.value,
                                            op: 'gte',
                                            value: 25,
                                          },
                                  ),
                                },
                              })
                            }
                          >
                            {[
                              ['presence', '人体'],
                              ['temperature', '温度℃'],
                              ['humidity', '湿度%'],
                              ['illuminance', '环境光lx'],
                              ['outdoorTemperature', '室外温度℃'],
                            ].map(([v, l]) => (
                              <option key={v} value={v}>
                                {l}
                              </option>
                            ))}
                          </select>
                        </label>
                        {c.kind === 'presence' ? (
                          <label>
                            是否有人
                            <select
                              value={String(c.equals)}
                              onChange={(e) =>
                                setDraft({
                                  ...draft,
                                  conditions: {
                                    all: draft.conditions.all.map((v, n) =>
                                      n === i ? { ...v, equals: e.target.value === 'true' } : v,
                                    ),
                                  },
                                })
                              }
                            >
                              <option value="false">无人</option>
                              <option value="true">有人</option>
                            </select>
                          </label>
                        ) : (
                          <>
                            <label>
                              比较
                              <select
                                value={c.op}
                                onChange={(e) =>
                                  setDraft({
                                    ...draft,
                                    conditions: {
                                      all: draft.conditions.all.map((v, n) =>
                                        n === i ? { ...v, op: e.target.value } : v,
                                      ),
                                    },
                                  })
                                }
                              >
                                {['lt', 'lte', 'gt', 'gte', 'eq'].map((op) => (
                                  <option key={op} value={op}>
                                    {operatorText[op]}
                                  </option>
                                ))}
                              </select>
                            </label>
                            <label>
                              阈值
                              <input
                                type="number"
                                step="any"
                                value={c.value}
                                onChange={(e) =>
                                  setDraft({
                                    ...draft,
                                    conditions: {
                                      all: draft.conditions.all.map((v, n) =>
                                        n === i ? { ...v, value: Number(e.target.value) } : v,
                                      ),
                                    },
                                  })
                                }
                              />
                            </label>
                          </>
                        )}
                        <div className="editor-row-action">
                          <button
                            type="button"
                            className="btn-text danger"
                            onClick={() =>
                              setDraft({
                                ...draft,
                                conditions: {
                                  all: draft.conditions.all.filter((_, n) => n !== i),
                                },
                              })
                            }
                          >
                            删除条件
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="editor-subblock">
                <div className="sub-head">
                  <h3>动作与可靠延时</h3>
                </div>
                <div className="editor-rows">
                  {draft.actions.map((a, i) => {
                    const caps =
                      types[devices[a.deviceId]?.deviceTypeId]?.capabilities.filter(
                        (c) => c.writable,
                      ) || [];
                    const cap = caps.find((c) => c.key === a.capability);
                    return (
                      <div key={a.id} className="editor-row">
                        <label>
                          动作设备
                          <select
                            aria-label={'动作设备' + (i + 1)}
                            value={a.deviceId}
                            onChange={(e) => {
                              const d = devices[e.target.value];
                              const c = types[d.deviceTypeId].capabilities.find((x) => x.writable);
                              setDraft({
                                ...draft,
                                actions: draft.actions.map((v, n) =>
                                  n !== i
                                    ? v
                                    : {
                                        id: a.id,
                                        deviceId: d.id,
                                        capability: c.key,
                                        value: c.defaultValue,
                                        delaySeconds: a.delaySeconds,
                                      },
                                ),
                              });
                            }}
                          >
                            {available.map((d) => (
                              <option key={d.id} value={d.id}>
                                {d.name}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          动作能力
                          <select
                            aria-label={'动作能力' + (i + 1)}
                            value={a.strategyRef || a.capability}
                            onChange={(e) => chooseCapability(i, e.target.value)}
                          >
                            {caps.map((c) => (
                              <option key={c.key} value={c.key}>
                                {c.label}
                                {c.unit ? ` (${c.unit})` : ''}
                              </option>
                            ))}
                            <option value="thermal_comfort">动态舒适温控（持续）</option>
                          </select>
                        </label>
                        {!a.strategyRef && cap && (
                          <label>
                            动作值
                            {cap.dataType === 'boolean' ? (
                              <select
                                aria-label={'动作值' + (i + 1)}
                                value={String(a.value)}
                                onChange={(e) =>
                                  changeAction(i, { value: e.target.value === 'true' })
                                }
                              >
                                <option value="false">关闭</option>
                                <option value="true">开启</option>
                              </select>
                            ) : cap.dataType === 'enum' ? (
                              <select
                                aria-label={'动作值' + (i + 1)}
                                value={a.value}
                                onChange={(e) => changeAction(i, { value: e.target.value })}
                              >
                                {cap.options.map((v) => (
                                  <option key={v}>{v}</option>
                                ))}
                              </select>
                            ) : (
                              <input
                                aria-label={'动作值' + (i + 1)}
                                type="number"
                                min={cap.min}
                                max={cap.max}
                                step={cap.step}
                                value={a.value}
                                onChange={(e) =>
                                  changeAction(i, { value: Number(e.target.value) })
                                }
                              />
                            )}
                          </label>
                        )}
                        <label>
                          延时真实秒
                          <input
                            aria-label={'延时真实秒' + (i + 1)}
                            type="number"
                            min={0}
                            max={3600}
                            value={a.delaySeconds}
                            onChange={(e) =>
                              changeAction(i, { delaySeconds: Number(e.target.value) })
                            }
                          />
                        </label>
                        <div className="editor-row-action">
                          <button
                            type="button"
                            className="btn-text danger"
                            onClick={() =>
                              setDraft({
                                ...draft,
                                actions: draft.actions.filter((_, n) => n !== i),
                              })
                            }
                          >
                            删除动作
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="editor-footer">
                <button type="button" className="btn-text accent" onClick={addAction}>
                  添加动作
                </button>
                <div className="editor-footer-right">
                  <button
                    type="button"
                    className="btn-text muted"
                    onClick={() => setDraft(null)}
                  >
                    关闭编辑器
                  </button>
                  <button type="submit" disabled={busy || !draft.actions.length}>
                    保存场景
                  </button>
                </div>
              </div>
            </form>
          </section>
        </>
      )}

      <div className="module-divider" />

      <section className="surface">
        <div className="block-head">
          <div className="block-title">
            <h2>执行记录与逐动作进度</h2>
            <InfoTip text="取消不撤销在途命令。温控首次求值完成后，持续控制器在自身接管期内独立工作；到期、手动接管、新场景或恢复自动会终止旧控制器。" />
          </div>
          <label className="inline-select">
            <span>执行记录</span>
            <select
              aria-label="执行记录"
              value={selected}
              onChange={(e) => {
                setSelected(e.target.value);
                setCurrent(null);
              }}
            >
              <option value="">选择执行记录</option>
              {executions.map((e) => (
                <option key={e.id} value={e.id}>
                  {local(e.createdAt)} · {scenes.find((s) => s.id === e.sceneId)?.name || e.sceneId}{' '}
                  · {statusText[e.id === current?.id ? current.status : e.status]}
                </option>
              ))}
            </select>
          </label>
        </div>

        {current ? (
          <>
            <div className="exec-meta">
              <div className="exec-meta-left">
                <strong
                  data-testid="execution-status"
                  className={`exec-status ${statusTone(current.status)}`}
                >
                  {statusText[current.status]}
                </strong>
                <span className="muted">
                  成功 {current.summary.success} · 失败 {current.summary.failed} · 超时{' '}
                  {current.summary.timeout} · 跳过 {current.summary.skipped} · 取消{' '}
                  {current.summary.cancelled}
                </span>
                <InfoTip
                  align="right"
                  text={`执行号：${current.id} · 场景 v${current.sceneVersion} / 配置 v${current.configVersion} / 进度 v${current.version}`}
                >
                  <code className="exec-id" data-testid="execution-id">
                    {current.id}
                  </code>
                </InfoTip>
              </div>
              {['pending', 'running'].includes(current.status) && (
                <button
                  type="button"
                  className="btn-text danger"
                  disabled={busy}
                  onClick={() =>
                    act(async () =>
                      setCurrent(
                        await api.write('/scene-executions/' + current.id + '/cancel', {
                          requestId: crypto.randomUUID(),
                        }),
                      ),
                    )
                  }
                >
                  取消未发送动作
                </button>
              )}
            </div>

            <div className="table-scroll execution-progress">
              <table>
                <thead>
                  <tr>
                    <th>动作</th>
                    <th>真实到期时间</th>
                    <th>进度 / 原因</th>
                    <th>命令追踪</th>
                  </tr>
                </thead>
                <tbody>
                  {current.actions.map((a) => (
                    <tr key={a.actionId}>
                      <td>
                        <div>{devices[a.deviceId]?.name || a.deviceId || a.actionId}</div>
                        <small className="muted">
                          {a.strategyRef
                            ? '持续动态温控'
                            : a.capability
                              ? `${types[devices[a.deviceId]?.deviceTypeId]?.capabilities.find((c) => c.key === a.capability)?.label || a.capability} = ${formatValue(a.value)}`
                              : a.actionId}{' '}
                          · 配置 v{a.configVersion ?? current.configVersion}
                        </small>
                      </td>
                      <td className="muted">{local(a.dueAt)}</td>
                      <td>
                        {statusText[a.status]} {reasonText[a.reason] || a.reason || ''}
                      </td>
                      <td>
                        {a.commandRequestIds.map((id) => (
                          <div key={id}>
                            <code>{id}</code>
                          </div>
                        ))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="muted">选择执行可恢复进度，暂无记录时先执行一个场景。</p>
        )}
      </section>
    </div>
  );
}
