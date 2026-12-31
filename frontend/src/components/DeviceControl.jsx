import { useEffect, useId, useState } from 'react';
import { useDevices } from '../stores/deviceStore';
import { formatValue } from '../formatValue';
import { InfoTip } from './InfoTip';

export const showValue = (value) =>
  typeof value === 'boolean' ? (value ? '开启' : '关闭') : formatValue(value);

export function CapabilityControl({ device, capability }) {
  const { pending, connection, controlAvailable, submit } = useDevices();
  const controlId = useId();
  const current = device.state[capability.key];
  const item = pending[`${device.id}/${capability.key}`];
  const [draft, setDraft] = useState(current ?? '');

  useEffect(() => {
    if (!item) setDraft(current ?? '');
  }, [current, item]);

  const disabled =
    !!item ||
    device.archived ||
    !controlAvailable ||
    !device.online ||
    device.stale ||
    !['live', 'polling'].includes(connection);

  function send(event) {
    event.preventDefault();
    submit(device.id, capability.key, capability.dataType === 'number' ? Number(draft) : draft);
  }

  const pendingNode = item && (
    <div className="cap-pending" data-testid={`pending-${capability.key}`}>
      <span>
        {item.waiting
          ? `发送中 · 目标 ${showValue(item.value)}`
          : `尚无执行终态，请查询 · 目标 ${showValue(item.value)}`}
      </span>
      <InfoTip align="right" icon="ID" text={item.requestId} />
    </div>
  );

  if (capability.dataType === 'boolean') {
    return (
      <div className="cap-row capability cap-bool">
        <div className="cap-bool-line">
          <label className="cap-label" htmlFor={controlId}>
            {capability.label}
          </label>
          <button
            id={controlId}
            type="button"
            className={`switch${current ? ' on' : ''}`}
            aria-label={`${capability.label}：${current ? '关闭' : '开启'}`}
            aria-pressed={!!current}
            disabled={disabled}
            onClick={() => submit(device.id, capability.key, !current)}
          />
        </div>
        {pendingNode}
      </div>
    );
  }

  return (
    <div className="cap-row capability">
      <div className="cap-head">
        <span className="cap-label">{capability.label}</span>
        <span className="cap-val">
          <span className="sr-only">确认值：</span>
          {showValue(current)}
          {capability.unit || ''}
        </span>
      </div>
      <form className="cap-inline" onSubmit={send}>
        {capability.dataType === 'enum' ? (
          <select
            className="cap-select"
            aria-label={`${capability.label}目标`}
            value={draft}
            disabled={disabled}
            onChange={(event) => setDraft(event.target.value)}
          >
            {capability.options.map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </select>
        ) : (
          <>
            <input
              className="cap-range"
              aria-label={`${capability.label}滑块`}
              type="range"
              min={capability.min}
              max={capability.max}
              step={capability.step}
              value={draft}
              disabled={disabled}
              onChange={(event) => setDraft(event.target.value)}
            />
            <input
              className="cap-num"
              aria-label={`${capability.label}目标`}
              type="number"
              required
              min={capability.min}
              max={capability.max}
              step={capability.step}
              value={draft}
              disabled={disabled}
              onChange={(event) => setDraft(event.target.value)}
            />
          </>
        )}
        <button
          type="submit"
          className="btn-text accent cap-apply"
          aria-label={`设置${capability.label}`}
          disabled={disabled}
        >
          应用
        </button>
      </form>
      {pendingNode}
    </div>
  );
}
