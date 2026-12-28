import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { useAuth } from '../stores/authStore';
import { useSpace } from '../stores/spaceStore';
import { DecisionExplanation } from '../components/DecisionExplanation';
import { formatValue } from '../formatValue';

const metrics = {
  temperature: ['室温', '℃'],
  humidity: ['湿度', '%'],
  illuminance: ['环境光照', 'lx'],
  presence: ['人体存在', ''],
  outdoorTemperature: ['室外温度', '℃'],
};
const local = (t) => new Date(t).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });
export function EnvironmentPage() {
  const admin = useAuth((s) => s.user.role === 'admin'),
    names = useSpace((s) => s.document?.rooms || []);
  const [data, setData] = useState(null),
    [sim, setSim] = useState(null),
    [logs, setLogs] = useState([]),
    [rows, setRows] = useState([]),
    [metric, setMetric] = useState('temperature'),
    [room, setRoom] = useState(''),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [value, setValue] = useState('25'),
    [valid, setValid] = useState(true);
  const roomId = room || data?.rooms[0]?.roomId;
  const [filter, setFilter] = useState('');
  useEffect(() => {
    let active = true,
      timer;
    async function read() {
      try {
        const path = '/decision-logs?newestFirst=true&pageSize=12' + (filter ? '&deviceId=' + filter : '');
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
      body: { expectedVersion: s.version, paused: s.paused, speed: s.speed, seed: s.seed, ...change },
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
  const current = data?.rooms.find((r) => r.roomId === roomId),
    numbers = rows.filter((r) => r.valid && typeof r.value === 'number');
  const lo = Math.min(...numbers.map((r) => r.value)) - 1,
    hi = Math.max(...numbers.map((r) => r.value)) + 1,
    t0 = Math.min(...numbers.map((r) => Date.parse(r.simulationAt))),
    t1 = Math.max(...numbers.map((r) => Date.parse(r.simulationAt)));
  const x = (r) => 45 + ((Date.parse(r.simulationAt) - t0) / (t1 - t0 || 1)) * 620,
    y = (r) => 180 - ((r.value - lo) / (hi - lo)) * 145;
  return (
    <div className="automation-page">
      <section className="surface">
        <h2>环境与动态温控</h2>
        <p className="hint">进程内环境模拟 · 单位 ℃ / % / lx · 暂停后读数仍按10真实秒过期。</p>
        <p>
          真实时间：{local(Date.now())}
          <br />
          仿真时间：
          <strong data-testid="simulation-time">{data ? local(data.simulationTime) : '读取中'}</strong>
          {sim && ` · ${sim.paused ? '已暂停' : sim.speed + '倍速'} · seed ${sim.seed} · v${sim.version}`}
        </p>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        {!data ? (
          <p>读取环境数据…</p>
        ) : !data.rooms.length ? (
          <p>尚未配置环境。请在「策略与绑定」中关联房间和传感器。</p>
        ) : (
          <>
            <label>
              环境房间
              <select aria-label="环境房间" value={roomId} onChange={(e) => setRoom(e.target.value)}>
                {data.rooms.map((r) => (
                  <option key={r.roomId} value={r.roomId}>
                    {names.find((n) => n.id === r.roomId)?.name || r.roomId}
                  </option>
                ))}
              </select>
            </label>
            <div className="environment-cards">
              {current &&
                Object.entries(metrics).map(([m, [label, unit]]) => (
                  <div
                    className={current[m].valid ? 'metric' : 'metric invalid'}
                    key={m}
                    data-testid={'env-' + m}
                  >
                    <small>{label}</small>
                    <strong>
                      {typeof current[m].value === 'number'
                        ? formatValue(current[m].value)
                        : current[m].value === null
                          ? '—'
                          : current[m].value
                            ? '有人'
                            : '无人'}{' '}
                      {unit}
                    </strong>
                    <span>{current[m].valid ? '有效' : '无效：' + current[m].reason}</span>
                    <small>{local(current[m].observedAt)}</small>
                  </div>
                ))}
            </div>
          </>
        )}
        {admin && sim && (
          <div className="editor-toolbar">
            <button
              className="small"
              disabled={busy}
              onClick={() => act(() => configure({ paused: !sim.paused }))}
            >
              {sim.paused ? '继续仿真' : '暂停仿真'}
            </button>
            <label>
              仿真倍速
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
                className="small secondary"
                disabled={busy || !sim.paused}
                onClick={() => act(() => profile(key))}
              >
                {label}
              </button>
            ))}
          </div>
        )}
      </section>
      {admin && roomId && (
        <section className="surface">
          <h2>模拟读数注入</h2>
          <p className="hint">仅演示管理员；60真实秒后恢复动力学。</p>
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
                <select aria-label="注入值" value={value} onChange={(e) => setValue(e.target.value)}>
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
            <label>
              <input type="checkbox" checked={valid} onChange={(e) => setValid(e.target.checked)} />
              有效读数
            </label>
            <button className="small" disabled={busy}>
              应用模拟读数
            </button>
            <button
              type="button"
              className="small secondary"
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
          </form>
        </section>
      )}
      <section className="surface">
        <h2>温控曲线与环境历史</h2>
        <label>
          趋势指标
          <select aria-label="趋势指标" value={metric} onChange={(e) => setMetric(e.target.value)}>
            {Object.entries(metrics).map(([key, [label]]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <p className="hint">横轴：仿真时间；最近一页100条持久读数，无效区间不连线。</p>
        {numbers.length > 1 ? (
          <svg className="environment-chart" viewBox="0 0 710 225" role="img" aria-label="环境真实历史曲线">
            <path d="M45 20V185H680" fill="none" stroke="#91afa0" />
            <text x="3" y="30">
              {hi.toFixed(1)}
            </text>
            <text x="3" y="185">
              {lo.toFixed(1)}
            </text>
            {rows.map((r, i) => {
              const p = rows[i - 1];
              return r.valid &&
                p?.valid &&
                Date.parse(r.simulationAt) > Date.parse(p.simulationAt) &&
                typeof r.value === 'number' &&
                typeof p.value === 'number' ? (
                <line key={i} x1={x(p)} y1={y(p)} x2={x(r)} y2={y(r)} stroke="#187562" strokeWidth="2" />
              ) : null;
            })}
            <text x="45" y="215">
              {local(numbers[0].simulationAt)}
            </text>
            <text x="680" y="215" textAnchor="end">
              {local(numbers.at(-1).simulationAt)}
            </text>
          </svg>
        ) : (
          <p>暂无足够的有效数值点形成趋势；人体以事件展示。</p>
        )}
        <details>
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
