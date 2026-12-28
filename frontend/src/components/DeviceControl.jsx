import { useEffect, useState } from 'react';
import { useDevices } from '../stores/deviceStore';

import { formatValue } from '../formatValue';

export const showValue = (value) => typeof value === 'boolean' ? (value ? '开启' : '关闭') : formatValue(value);

export function CapabilityControl({device, capability}) {
  const {pending, connection, controlAvailable, submit} = useDevices();
  const current = device.state[capability.key];
  const item = pending[`${device.id}/${capability.key}`];
  const [draft, setDraft] = useState(current ?? '');
  useEffect(() => { if (!item) setDraft(current ?? ''); }, [current, item]);
  const disabled = !!item || device.archived || !controlAvailable || !device.online || device.stale || !['live', 'polling'].includes(connection);
  function send(event) {
    event.preventDefault();
    submit(device.id, capability.key, capability.dataType === 'number' ? Number(draft) : draft);
  }
  return <div className="capability"><div className="cap-heading"><strong>{capability.label}</strong><span>确认值：{showValue(current)}{capability.unit || ''}</span></div>
    {capability.dataType === 'boolean' ? <button disabled={disabled} onClick={() => submit(device.id, capability.key, !current)}>{capability.label}：{current ? '关闭' : '开启'}</button> :
      <form className="cap-form" onSubmit={send}><label>{capability.label}目标
        {capability.dataType === 'enum' ? <select aria-label={`${capability.label}目标`} value={draft} disabled={disabled} onChange={event => setDraft(event.target.value)}>{capability.options.map(option => <option key={option}>{option}</option>)}</select> :
          <><input aria-label={`${capability.label}滑块`} type="range" min={capability.min} max={capability.max} step={capability.step} value={draft} disabled={disabled} onChange={event => setDraft(event.target.value)}/><input aria-label={`${capability.label}目标`} type="number" required min={capability.min} max={capability.max} step={capability.step} value={draft} disabled={disabled} onChange={event => setDraft(event.target.value)}/></>}</label>
      <button disabled={disabled}>设置{capability.label}</button></form>}
    {item && <p className="pending" data-testid={`pending-${capability.key}`}>{item.waiting ? '发送中，等待确认' : '尚无执行终态，请查询；当前值仍为上次确认'} · 目标 {showValue(item.value)}<br/><code>{item.requestId}</code></p>}
  </div>;
}
