import { useEffect, useRef, useState } from 'react';
import { assistant } from '../api/assistant';
import { showValue } from '../components/DeviceControl';
import { useSpace } from '../stores/spaceStore';
import './assistant.css';

const labels = {
  pending: '排队中', running: '执行中', sent: '已下发', success: '成功', failed: '失败',
  timeout: '超时', skipped: '已跳过', cancelled: '已取消', partial: '部分成功',
};
const reasons = {
  manual_override: '手动接管中', device_offline: '设备离线', device_archived: '设备已归档',
  superseded: '已被新操作替代', lease_expired: '接管已到期', expired: '动作已过期',
  simulation_paused: '仿真已暂停', invalid_readings: '传感器读数无效',
  away_someone_home: '仍有人在家', away_presence_unknown: '无法确认全屋无人',
  literal: '', binding_invalid: '绑定失效', condition_not_met: '条件未满足',
};
const active = status => ['pending', 'sent', 'running'].includes(status);
const examples = ['把客厅空调调到26度', '打开灯', '把窗帘开合50%', '执行回家模式'];

function Progress({ id, actions }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let timer, stopped = false;
    async function poll() {
      try {
        const next = await assistant.read(id);
        if (stopped) return;
        setResult(next);
        setError('');
        if (!active(next.scene?.status) && !next.commands.some(c => active(c.status))) return;
      } catch (e) {
        setError(e.message + '，将继续核对执行结果。');
      }
      if (!stopped) timer = setTimeout(poll, 800);
    }
    poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [id]);
  const name = key => actions.find(a => a.deviceId === key)?.device || key;
  return <section className="surface" aria-live="polite">
    <h2>执行进度</h2>
    {error && <p className="error">{error}</p>}
    {!result && <p>服务端已受理，等待设备回执…</p>}
    {result?.scene && <>
      <h3>场景 · {labels[result.scene.status]}</h3>
      {result.scene.actions.map(a => <p key={a.actionId}>{name(a.deviceId)} · {a.capability || '动态温控'} · {labels[a.status]} {reasons[a.reason] ?? a.reason}</p>)}
    </>}
    {result?.commands.map(c => <div className="nl-row" key={c.requestId}>
      <span>{name(c.deviceId)} · {actions.find(a => a.deviceId === c.deviceId && a.capability === c.capability)?.label || c.capability} · {showValue(c.value)}</span>
      <strong data-testid="nl-result">{labels[c.status]} {c.errorCode}</strong>
    </div>)}
  </section>;
}

export function AssistantPage() {
  const rooms = useSpace(s => s.base?.rooms);
  const [text, setText] = useState('');
  const [mode, setMode] = useState('auto');
  const [preview, setPreview] = useState(null);
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [retry, setRetry] = useState(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const waiting = preview && !job && !notice && !retry && ['needs_clarification','needs_confirmation'].includes(preview.status);
  const locked = busy || waiting || !!retry;
  useEffect(() => {
    if (!waiting || busy) return;
    const timer = setTimeout(() => setNotice('预览已过期，请重新发送指令。'), Math.max(0, Date.parse(preview.expiresAt) - Date.now()));
    return () => clearTimeout(timer);
  }, [preview, waiting, busy]);
  async function run(fn) {
    setBusy(true);
    setError('');
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  async function execute(p, body = { requestId: crypto.randomUUID(), parseId: p.parseId, confirmationId: p.confirmationId }) {
    try {
      const accepted = await assistant.execute(body);
      setJob({ id: accepted.executionId, actions: p.actions });
      setRetry(null);
    } catch (e) {
      if (e.uncertain || e.status >= 500) setRetry(body);
      else { setRetry(null); setNotice('未受理，请重新解析。'); }
      throw e;
    }
  }
  function parse(deviceId) {
    run(async () => {
      const clarification = deviceId ? { parseId: preview.parseId, deviceIds: [deviceId] } : undefined;
      setPreview(null);
      setJob(null);
      setNotice('');
      const p = await assistant.parse(text.trim(), mode, clarification);
      if (!mounted.current) return;
      setPreview(p);
      if (p.status === 'ready') await execute(p);
    });
  }
  function cancel() {
    run(async () => {
      await assistant.cancel(preview.parseId);
      setNotice('已取消，未下发命令。');
    });
  }
  function edit(value) {
    setText(value);
    setPreview(null);
    setNotice('');
    setError('');
  }
  const intent = preview?.intents[preview.clarificationIndex];
  return <div className="nl-page">
    <section className="surface">
      <h2>家庭助手</h2>
      <p>唯一且低风险的指令会自动执行。涉及多台设备或接近温度上下限时，请先核对预览。</p>
      {mode === 'auto' && <p>如已配置外部模型，将发送指令、房间与设备名称、能力和场景名称。选择“仅关键词”可在本地解析。</p>}
      <form onSubmit={e => { e.preventDefault(); if (!locked && text.trim()) parse(); }}>
        <label>解析方式<select value={mode} disabled={locked} onChange={e => { setMode(e.target.value); edit(text); }}>
          <option value="auto">自动（优先模型）</option>
          <option value="keyword">仅关键词</option>
        </select></label>
        <label>控制指令<input maxLength={500} placeholder={examples[0]} disabled={locked} value={text} onChange={e => edit(e.target.value)}/></label>
        <button disabled={locked || !text.trim()}>{busy ? '处理中…' : '发送指令'}</button>
      </form>
      <div className="nl-buttons">{examples.map(s => <button className="secondary small" key={s} disabled={locked} onClick={() => edit(s)}>{s}</button>)}</div>
    </section>
    {error && <p className="error" role="alert">{error}</p>}
    {preview && <section className="surface">
      <h2>动作预览 <span className="scene-status">{preview.parser === 'llm' ? '大模型解析' : preview.fallbackReason ? '关键词降级' : '关键词解析'}</span></h2>
      {preview.fallbackReason && <p>降级原因：{preview.fallbackReason}，本次使用本地关键词。</p>}
      <p role="status">{notice || (job ? '已受理，请查看逐项执行结果。' : preview.reason)}</p>
      {waiting && intent && <>
        <p>请选择「{intent.room}{intent.device}」对应的设备</p>
        <div className="nl-buttons">{preview.candidates.map(d => <button className="secondary" key={d.id} disabled={busy || !d.online || d.stale} onClick={() => parse(d.id)}>
          {rooms?.find(r => r.id === d.roomId)?.name || '未分区'} · {d.name} · {d.id.slice(-8)} {(!d.online || d.stale) && '离线'}
        </button>)}</div>
      </>}
      {preview.actions.map((a,i) => <div className="nl-row" key={i}>
        <span>{a.room || '未分区'} · {a.device} <small>{a.deviceId.slice(-8)}</small></span>
        <strong>{a.label} {a.value === null ? '按到期读数求值' : showValue(a.value)}{a.unit}</strong>
        <span>{a.delaySeconds ? '延时 ' + a.delaySeconds + ' 秒' : '无延时'}</span>
      </div>)}
      {waiting && <div className="nl-buttons">
        {preview.status === 'needs_confirmation' && <button disabled={busy} onClick={() => run(() => execute(preview))}>确认执行</button>}
        <button className="secondary" disabled={busy} onClick={cancel}>取消</button>
        <small>预览至 {new Date(preview.expiresAt).toLocaleTimeString('zh-CN',{timeZone:'Asia/Shanghai'})} 有效（北京时间）</small>
        {error && <button className="secondary" onClick={() => edit(text)}>重新输入</button>}
      </div>}
      {retry && <button disabled={busy} onClick={() => run(() => execute(preview,retry))}>用原请求号重试</button>}
    </section>}
    {job && <Progress key={job.id} {...job}/>}
  </div>;
}
