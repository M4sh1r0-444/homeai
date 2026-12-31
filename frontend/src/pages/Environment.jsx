import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { useAuth } from '../stores/authStore';
import { useSpace } from '../stores/spaceStore';
import { DecisionExplanation } from '../components/DecisionExplanation';
import { InfoTip } from '../components/InfoTip';
import { formatValue } from '../formatValue';

const metrics = {
  temperature: ['室温', '℃'],
  humidity: ['湿度', '%'],
  illuminance: ['环境光照', 'lx'],
  presence: ['人体存在', ''],
  outdoorTemperature: ['室外温度', '℃'],
};

const local = (t) =>
  new Date(t).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

export function EnvironmentPage() {
  const admin = useAuth((s) => s.user.role === 'admin');
  const names = useSpace((s) => s.document?.rooms || []);
  const [data, setData] = useState(null);
  const [sim, setSim] = useState(null);
  const [logs, setLogs] = useState([]);
  const [rows, setRows] = useState([]);
  const [metric, setMetric] = useState('temperature');
  const [room, setRoom] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [value, setValue] = useState('25');
  const [valid, setValid] = useState(true);
  const [filter, setFilter] = useState('');
  const [simOpen, setSimOpen] = useState(false);

  const roomId = room || data?.rooms[0]?.roomId;

  useEffect(() => {
    let active = true;
    let timer;
    async function read() {
      try {
        const path =
          '/decision-logs?newestFirst=true&pageSize=12' + (filter ? '&deviceId=' + filter : '');
        const [d, l, s] = await Promise.all([
          api('/env/latest'),
          api(path),
          admin ? api('/simulator') : null,
        ]);
        if (active) {
          setData(d);
          setLogs(l.items);
          setSim(s);
        }
      } catch (e) {
        if (active) setError(e.message);
      } finally {
        if (active) timer = setTimeout(read, 1500);
      }
    }
    read();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [admin, filter]);

  useEffect(() => {
    if (!roomId) return;
    let active = true;
    async function read() {
      try {
        const path = `/env/readings?roomId=${roomId}&metric=${metric}&pageSize=100`;
        const first = await api(path);
        const last = Math.max(1, Math.ceil(first.total / 100));
        const result = last === 1 ? first : await api(`${path}&page=${last}`);
        if (active) setRows(result.items);
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    read();
    const timer = setInterval(read, 3000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [roomId, metric]);

  async function act(work) {
    setBusy(true);
    setError('');
    try {
      await work();
      setData(await api('/env/latest'));
      if (admin) setSim(await api('/simulator'));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function configure(change) {
    const s = await api('/simulator');
    await api('/simulator', {
      method: 'PUT',
      body: {
        expectedVersion: s.version,
        paused: s.paused,
        speed: s.speed,
        seed: s.seed,
        ...change,
      },
    });
  }

  async function profile(kind) {
    const s = await api('/simulator');
    await api('/simulator/profile', {
      method: 'POST',
      body: {
        expectedVersion: s.version,
        profile: kind,
        seed: 42,
        simulationTime: kind === 'hot_humid' ? '2026-07-01T06:00:00Z' : '2026-07-01T15:30:00Z',
      },
    });
  }

  const current = data?.rooms.find((r) => r.roomId === roomId);
  const numbers = rows.filter((r) => r.valid && typeof r.value === 'number');
  const hasTrend = numbers.length > 1;
  const lo = hasTrend ? Math.min(...numbers.map((r) => r.value)) - 1 : 0;
  const hi = hasTrend ? Math.max(...numbers.map((r) => r.value)) + 1 : 1;
  const t0 = hasTrend ? Math.min(...numbers.map((r) => Date.parse(r.simulationAt))) : 0;
  const t1 = hasTrend ? Math.max(...numbers.map((r) => Date.parse(r.simulationAt))) : 1;
  const x = (r) => 46 + ((Date.parse(r.simulationAt) - t0) / (t1 - t0 || 1)) * 634;
  const y = (r) => 178 - ((r.value - lo) / (hi - lo)) * 144;

  const segments = [];
  if (hasTrend) {
    let seg = [];
    for (const r of rows) {
      if (r.valid && typeof r.value === 'number') {
        const prev = seg.at(-1);
        if (!prev || Date.parse(r.simulationAt) > Date.parse(prev.simulationAt)) {
          seg.push(r);
        } else {
          if (seg.length > 1) segments.push(seg);
          seg = [r];
        }
      } else {
        if (seg.length > 1) segments.push(seg);
        seg = [];
      }
    }
    if (seg.length > 1) segments.push(seg);
  }

  return (
    <div className="automation-page">
      <section className="surface">
        <h2 className="sr-only">环境与动态温控</h2>

        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}

        {!data ? (
          <p className="muted">读取环境数据…</p>
        ) : !data.rooms.length ? (
          <p className="muted">尚未配置环境。请在「策略与绑定」中关联房间和传感器。</p>
        ) : (
          <div className="kpi-open">
            {current &&
              Object.entries(metrics).map(([m, [label, unit]]) => {
                const item = current[m];
                const display =
                  typeof item.value === 'number'
                    ? formatValue(item.value)
                    : item.value === null
                      ? '—'
                      : item.value
                        ? '有人'
                        : '无人';
                return (
                  <div
                    className={item.valid ? 'kpi-item' : 'kpi-item invalid'}
                    key={m}
                    data-testid={'env-' + m}
                  >
                    <div className="kpi-label">
                      <span>{label}</span>
                      <InfoTip icon="ⓘ" text={`采集时间：${local(item.observedAt)}`} />
                    </div>
                    <strong className="kpi-value">
                      {unit ? `${display} ${unit}` : display}
                    </strong>
                    <span className={item.valid ? 'kpi-state ok' : 'kpi-state warn'}>
                      {item.valid ? '有效' : `无效：${item.reason}`}
                    </span>
                  </div>
                );
              })}
          </div>
        )}

        <div className="env-toolbar">
          <div className="env-toolbar-left">
            {data && data.rooms.length > 0 && (
              <label className="inline-select">
                <span>环境房间</span>
                <select
                  aria-label="环境房间"
                  value={roomId}
                  onChange={(e) => setRoom(e.target.value)}
                >
                  {data.rooms.map((r) => (
                    <option key={r.roomId} value={r.roomId}>
                      {names.find((n) => n.id === r.roomId)?.name || r.roomId}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <div className="sim-clock">
              <span className="sim-clock-label">仿真时间</span>
              <strong data-testid="simulation-time">
                {data ? local(data.simulationTime) : '读取中'}
              </strong>
              {sim && (
                <>
                  <span className="sim-clock-meta">
                    {sim.paused ? '已暂停' : `${sim.speed}倍速`}
                  </span>
                  <InfoTip
                    icon="ⓘ"
                    text={`真实时间：${local(Date.now())} · seed ${sim.seed} · v${sim.version}`}
                  />
                </>
              )}
            </div>
          </div>

          {admin && sim && (
            <button
              type="button"
              className="btn-text accent"
              aria-expanded={simOpen}
              onClick={() => setSimOpen((open) => !open)}
            >
              仿真与读数注入 {simOpen ? '▴' : '▾'}
            </button>
          )}
        </div>

        {admin && sim && simOpen && (
          <div className="sim-drawer">
            <div className="sim-drawer-controls">
              <button
                type="button"
                disabled={busy}
                onClick={() => act(() => configure({ paused: !sim.paused }))}
              >
                {sim.paused ? '继续仿真' : '暂停仿真'}
              </button>
              <label className="inline-select">
                <span>仿真倍速</span>
                <select
                  aria-label="仿真倍速"
                  value={sim.speed}
                  disabled={busy}
                  onChange={(e) => act(() => configure({ speed: Number(e.target.value) }))}
                >
                  {[1, 10, 60].map((n) => (
                    <option key={n} value={n}>
                      {n}倍
                    </option>
                  ))}
                </select>
              </label>
              {[
                ['hot_humid', '高温高湿配置'],
                ['sleep_conflict', '睡眠照明配置'],
              ].map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className="btn-text"
                  disabled={busy || !sim.paused}
                  onClick={() => act(() => profile(key))}
                >
                  {label}
                </button>
              ))}
              <InfoTip
                align="right"
                text="切换预设场景配置前需先暂停仿真；模拟读数注入仅演示管理员可用，60 真实秒后恢复动力学。"
              />
            </div>

            {roomId && (
              <form
                className="inline-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  act(() =>
                    api(`/simulator/rooms/${roomId}/reading`, {
                      method: 'POST',
                      body: {
                        metric,
                        value: metric === 'presence' ? value === 'true' : Number(value),
                        valid,
                        durationSeconds: 60,
                      },
                    }),
                  );
                }}
              >
                <label>
                  注入指标
                  <select
                    aria-label="注入指标"
                    value={metric}
                    onChange={(e) => {
                      setMetric(e.target.value);
                      setValue(e.target.value === 'presence' ? 'false' : '25');
                    }}
                  >
                    {Object.entries(metrics).map(([key, [label]]) => (
                      <option key={key} value={key}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  注入值
                  {metric === 'presence' ? (
                    <select
                      aria-label="注入值"
                      value={value}
                      onChange={(e) => setValue(e.target.value)}
                    >
                      <option value="false">无人</option>
                      <option value="true">有人</option>
                    </select>
                  ) : (
                    <input
                      aria-label="注入值"
                      type="number"
                      step="any"
                      value={value}
                      onChange={(e) => setValue(e.target.value)}
                    />
                  )}
                </label>
                <label className="check-inline">
                  <input
                    type="checkbox"
                    checked={valid}
                    onChange={(e) => setValid(e.target.checked)}
                  />
                  <span>有效读数</span>
                </label>
                <div className="form-actions">
                  <button type="submit" disabled={busy}>
                    应用模拟读数
                  </button>
                  <button
                    type="button"
                    className="btn-text muted"
                    disabled={busy}
                    onClick={() =>
                      act(() =>
                        api(`/simulator/rooms/${roomId}/reading`, {
                          method: 'POST',
                          body: { metric, value: null, valid: false, durationSeconds: 0 },
                        }),
                      )
                    }
                  >
                    恢复该指标
                  </button>
                </div>
              </form>
            )}
          </div>
        )}
      </section>

      <div className="module-divider" />

      <section className="surface">
        <div className="block-head">
          <div className="block-title">
            <h2>温控曲线与环境历史</h2>
            <InfoTip text="横轴为仿真时间；最近一页 100 条持久读数，无效区间不连线。" />
          </div>
          <label className="inline-select">
            <span>趋势指标</span>
            <select
              aria-label="趋势指标"
              value={metric}
              onChange={(e) => setMetric(e.target.value)}
            >
              {Object.entries(metrics).map(([key, [label]]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {hasTrend ? (
          <svg
            className="environment-chart"
            viewBox="0 0 710 216"
            role="img"
            aria-label="环境真实历史曲线"
          >
            <path d="M46 22V182H684" fill="none" stroke="rgba(28, 38, 48, 0.14)" strokeWidth="1" />
            <text x="4" y="30">
              {hi.toFixed(1)}
            </text>
            <text x="4" y="182">
              {lo.toFixed(1)}
            </text>
            {segments.map((seg, idx) => (
              <polyline
                key={idx}
                points={seg.map((r) => `${x(r).toFixed(1)},${y(r).toFixed(1)}`).join(' ')}
                fill="none"
                stroke="#3b556e"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            ))}
            <text x="46" y="206">
              {local(numbers[0].simulationAt)}
            </text>
            <text x="684" y="206" textAnchor="end">
              {local(numbers.at(-1).simulationAt)}
            </text>
          </svg>
        ) : (
          <p className="muted">暂无足够的有效数值点形成趋势；人体以事件展示。</p>
        )}

        <details className="env-readings-details">
          <summary>环境读数记录（{rows.length}条）</summary>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>真实时间</th>
                  <th>仿真时间</th>
                  <th>值</th>
                  <th>有效性</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i}>
                    <td>{local(r.observedAt)}</td>
                    <td>{local(r.simulationAt)}</td>
                    <td>
                      {formatValue(r.value)} {metrics[metric][1]}
                    </td>
                    <td>{r.valid ? '有效' : r.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>

      <div className="module-divider" />

      <DecisionExplanation
        logs={logs}
        filter={filter}
        onFilter={(id) => {
          setLogs([]);
          setFilter(id);
        }}
      />
    </div>
  );
}
