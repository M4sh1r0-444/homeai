import { useDevices } from '../stores/deviceStore';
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
  const value = typeof r.value === 'boolean' ? (r.value ? '有人' : '无人') : formatValue(r.value) + unit;
  return name + ' ' + (r.valid ? value : '无效（' + label(r.reason) + '）');
}
const time = (t) => new Date(t).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

function Decision({ record, device, type }) {
  const { input: d, matchedRules, candidates, admitted, suppressed } = record;
  const actions = (list) =>
    list
      ?.map(([k, v]) => {
        const cap = type?.capabilities.find((c) => c.key === k);
        const val = typeof v === 'boolean' ? (v ? '开启' : '关闭') : (values[v] ?? formatValue(v)) + (cap?.unit || '');
        return (cap?.label || k) + ' ' + val;
      })
      .join('，') || '保持确认状态';
  return (
    <article className="decision" data-testid="decision-explanation">
      <div className="decision-heading">
        <strong>
          {device?.name || d.deviceId} · {label(d.reason)}
        </strong>
        <span>{d.ownerId ? '场景自身持续温控' : '环境自动'}</span>
      </div>
      <small>
        {time(d.realTime)} · 配置 v{record.configVersion}
        {d.bindingVersion ? ' / 绑定 v' + d.bindingVersion : ''}
      </small>
      {d.inputs && (
        <p>
          输入　
          {Object.entries(d.inputs)
            .map(([key, r]) => reading(key, r))
            .join(' · ')}{' '}
          · 无人累计 {Math.round(d.absenceSimSeconds || 0)} 仿真秒
        </p>
      )}
      {d.Tin != null && (
        <p>
          温控　室内 {formatValue(d.Tin)}℃ / 室外 {formatValue(d.Tout)}℃ / 湿度 {formatValue(d.H)}% · {values[d.season] || d.season}（
          {values[d.seasonSource] || d.seasonSource}） · raw={formatValue(d.raw)}℃ → Tset={formatValue(d.Tset)}℃ ·
          间隔剩余 {formatValue(d.remainingSimSeconds ?? 0)} 仿真秒
        </p>
      )}
      <p>命中规则　{matchedRules.map(label).join('、') || '无'}</p>
      <p>
        候选　
        {candidates
          .map(
            (c) =>
              label(c.rule || 'thermal_comfort') + ' [' + (c.priority ?? '舒适') + '] ' + actions(c.actions),
          )
          .join(' · ') || '无'}
      </p>
      <p className="admitted">
        获准　
        {admitted
          .map(
            (c) =>
              label(c.rule || 'thermal_comfort') +
              ' · ' +
              actions(c.actions) +
              (c.reason ? '（' + label(c.reason) + '）' : ''),
          )
          .join('、') || '无'}
      </p>
      <p className="suppressed">
        抑制　
        {suppressed.map((c) => (c.rule ? label(c.rule) + ' · ' : '') + label(c.reason)).join('、') || '无'}
      </p>
      {d.lease && (
        <p>
          当时由{d.lease.source === 'manual' ? '手动' : '场景'}接管，计划到期 {time(d.lease.expiresAt)}
        </p>
      )}
      <details>
        <summary>设备与执行标识</summary>
        <p>
          设备 {d.deviceId} · 仿真时间 {time(d.simulationTime)}
        </p>
        {(d.ownerId || d.lease) && <p>接管所有者 {d.ownerId || d.lease.ownerId}</p>}
        {d.fences && (
          <p>
            持久 fence <code>{JSON.stringify(d.fences)}</code> · 动作组 <code>{d.groupId}</code>
          </p>
        )}
        {record.requestId && <p>请求 {record.requestId}</p>}
      </details>
    </article>
  );
}

export function DecisionExplanation({ logs, filter, onFilter }) {
  const { devices, types } = useDevices();
  return (
    <section className="surface">
      <h2>环境仲裁与温控决策解释</h2>
      <p className="hint">最近 12 次决策变化，输入为当时的快照。稳定结果合并记录，获准命令仍需设备确认。</p>
      <label>
        筛选设备{' '}
        <select value={filter} onChange={(e) => onFilter(e.target.value)}>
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
      {logs.length ? (
        logs.map((d) => {
          const device = devices[d.input.deviceId];
          return (
            <Decision key={d.decisionId} record={d} device={device} type={types[device?.deviceTypeId]} />
          );
        })
      ) : (
        <p>尚无决策，配置绑定并继续仿真后求值。</p>
      )}
    </section>
  );
}
