import { useState } from 'react';
import { useDevices } from '../stores/deviceStore';
import { InfoTip } from './InfoTip';
import { formatValue } from '../formatValue';

const labels = {
  automatic_lighting: '低光照自动照明',
  sufficient_light: '充足光照关灯',
  absence_energy: '无人节能',
  high_humidity: '高湿除湿',
  dehumidify_end: '除湿结束',
  thermal_comfort: '动态温控',
  manual_override: '手动接管，环境动作让位',
  scene_override: '场景接管，外来环境动作让位',
  temperature_outside_comfort: '室温超出本季舒适区，优先温控',
  dry_inside_comfort: '室温处于舒适区，优先除湿',
  absence_cancels_comfort: '无人已达阈值，取消舒适需求',
  dry_demand_released: '除湿需求已释放，按当前温控判断',
  pending_group: '等待前次命令确认',
  target_satisfied: '当前确认状态已满足，无需重复下令',
  invalid_readings: '必要传感器读数无效',
  binding_invalid: '绑定失效，需重新确认',
  hold: '滞回区间保持',
  minimum_interval: '最短启停间隔保护',
  start_threshold: '达到开机阈值',
  stop_threshold: '达到关机阈值',
  target_changed: '动态目标改变',
  natural_ventilation: '建议自然通风',
  safe_mode_switch: '先关机确认，再安全切换模式',
  dehumidify: '高湿除湿',
  lower_rule_priority: '较低环境规则优先级',
  device_offline: '设备离线',
};
const label = (k) => labels[k] || k;

const metrics = {
  temperature: ['室温', '℃'],
  outdoorTemperature: ['室外', '℃'],
  humidity: ['湿度', '%'],
  presence: ['人体', ''],
  illuminance: ['环境光', ' lx'],
};

const values = {
  cool: '制冷',
  heat: '制热',
  dry: '除湿',
  summer: '夏季',
  winter: '冬季',
  transition: '过渡季',
  calendar: '日历',
  outdoor: '室外温度',
  month: '月份',
};

function reading(key, r) {
  const [name, unit] = metrics[key] || [key, ''];
  const value =
    typeof r.value === 'boolean' ? (r.value ? '有人' : '无人') : formatValue(r.value) + unit;
  return `${name} ${r.valid ? value : `无效（${label(r.reason)}）`}`;
}

const fullTime = (t) =>
  new Date(t).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

const shortTime = (t) =>
  new Date(t).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

function DecisionRow({ record, device, type, expanded, onToggle }) {
  const { input: d, matchedRules, candidates, admitted, suppressed } = record;
  const actions = (list) =>
    list
      ?.map(([k, v]) => {
        const cap = type?.capabilities.find((c) => c.key === k);
        const val =
          typeof v === 'boolean'
            ? v
              ? '开启'
              : '关闭'
            : (values[v] ?? formatValue(v)) + (cap?.unit || '');
        return `${cap?.label || k} ${val}`;
      })
      .join('，') || '保持确认状态';

  const summaryParts = [];
  const push = (text) => {
    if (text && !summaryParts.includes(text)) summaryParts.push(text);
  };
  push(label(d.reason));
  for (const r of matchedRules) push(label(r));
  if (admitted.length) {
    for (const c of admitted) {
      if (c.rule) push(label(c.rule));
      push(actions(c.actions));
      if (c.reason) push(label(c.reason));
    }
  } else if (suppressed.length) {
    for (const c of suppressed) {
      if (c.rule) push(label(c.rule));
      if (c.reason) push(label(c.reason));
    }
  }

  const outcome = admitted.length
    ? { text: '获准', cls: 'ok' }
    : suppressed.length
      ? { text: '抑制', cls: 'warn' }
      : { text: '保持', cls: 'muted' };

  return (
    <article
      className="log-item"
      data-testid="decision-explanation"
      data-expanded={expanded ? 'true' : 'false'}
    >
      <button
        type="button"
        className="log-row"
        aria-expanded={expanded}
        onClick={onToggle}
      >
        <span className="log-time">{shortTime(d.realTime)}</span>
        <span className="log-device">{device?.name || d.deviceId}</span>
        <span className="log-summary">{summaryParts.join(' · ')}</span>
        <span className="log-status">
          <span className={`log-tag ${outcome.cls}`}>{outcome.text}</span>
          <span className="log-chevron" aria-hidden="true">
            {expanded ? '▴' : '▾'}
          </span>
        </span>
      </button>

      {expanded && (
        <div className="log-detail">
          <p className="log-meta">
            <span>{fullTime(d.realTime)}</span>
            <span>{d.ownerId ? '场景自身持续温控' : '环境自动'}</span>
            <span>
              配置 v{record.configVersion}
              {d.bindingVersion ? ` / 绑定 v${d.bindingVersion}` : ''}
            </span>
          </p>
          {d.inputs && (
            <p>
              <span className="log-field">输入</span>
              {Object.entries(d.inputs)
                .map(([key, r]) => reading(key, r))
                .join(' · ')}{' '}
              · 无人累计 {Math.round(d.absenceSimSeconds || 0)} 仿真秒
            </p>
          )}
          {d.Tin != null && (
            <p>
              <span className="log-field">温控</span>
              室内 {formatValue(d.Tin)}℃ / 室外 {formatValue(d.Tout)}℃ / 湿度 {formatValue(d.H)}% ·{' '}
              {values[d.season] || d.season}（{values[d.seasonSource] || d.seasonSource}） · raw=
              {formatValue(d.raw)}℃ → Tset={formatValue(d.Tset)}℃ · 间隔剩余{' '}
              {formatValue(d.remainingSimSeconds ?? 0)} 仿真秒
            </p>
          )}
          <p>
            <span className="log-field">命中规则</span>
            {matchedRules.map(label).join('、') || '无'}
          </p>
          <p>
            <span className="log-field">候选</span>
            {candidates
              .map(
                (c) =>
                  `${label(c.rule || 'thermal_comfort')} [${c.priority ?? '舒适'}] ${actions(c.actions)}`,
              )
              .join(' · ') || '无'}
          </p>
          <p className="ok-text">
            <span className="log-field">获准</span>
            {admitted
              .map(
                (c) =>
                  `${label(c.rule || 'thermal_comfort')} · ${actions(c.actions)}${c.reason ? `（${label(c.reason)}）` : ''}`,
              )
              .join('、') || '无'}
          </p>
          <p className="warn-text">
            <span className="log-field">抑制</span>
            {suppressed
              .map((c) => `${c.rule ? `${label(c.rule)} · ` : ''}${label(c.reason)}`)
              .join('、') || '无'}
          </p>
          {d.lease && (
            <p>
              <span className="log-field">接管</span>
              当时由{d.lease.source === 'manual' ? '手动' : '场景'}接管，计划到期{' '}
              {fullTime(d.lease.expiresAt)}
            </p>
          )}
          <p className="log-ids">
            <span className="log-field">标识</span>
            设备 <code>{d.deviceId}</code> · 仿真时间 {fullTime(d.simulationTime)}
            {(d.ownerId || d.lease) && (
              <>
                {' '}
                · 接管所有者 <code>{d.ownerId || d.lease.ownerId}</code>
              </>
            )}
            {d.fences && (
              <>
                {' '}
                · fence <code>{JSON.stringify(d.fences)}</code> · 动作组 <code>{d.groupId}</code>
              </>
            )}
            {record.requestId && (
              <>
                {' '}
                · 请求 <code>{record.requestId}</code>
              </>
            )}
          </p>
        </div>
      )}
    </article>
  );
}

export function DecisionExplanation({ logs, filter, onFilter }) {
  const { devices, types } = useDevices();
  const [expanded, setExpanded] = useState({});

  function toggle(id) {
    setExpanded((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  return (
    <section className="surface">
      <div className="block-head">
        <div className="block-title">
          <h2>环境仲裁与温控决策解释</h2>
          <InfoTip text="最近 12 次决策变化快照。点击任意记录展开完整温控公式与仲裁细节。" />
        </div>
        <label className="inline-select">
          <span>筛选设备</span>
          <select aria-label="筛选设备" value={filter} onChange={(e) => onFilter(e.target.value)}>
            <option value="">全部设备</option>
            {Object.values(devices)
              .filter((d) => types[d.deviceTypeId]?.capabilities.some((c) => c.writable))
              .map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} · {d.id.slice(-6)}
                </option>
              ))}
          </select>
        </label>
      </div>

      {logs.length ? (
        <div className="log-list">
          {logs.map((d) => {
            const device = devices[d.input.deviceId];
            return (
              <DecisionRow
                key={d.decisionId}
                record={d}
                device={device}
                type={types[device?.deviceTypeId]}
                expanded={!!expanded[d.decisionId]}
                onToggle={() => toggle(d.decisionId)}
              />
            );
          })}
        </div>
      ) : (
        <p className="muted">尚无决策，配置绑定并继续仿真后求值。</p>
      )}
    </section>
  );
}
