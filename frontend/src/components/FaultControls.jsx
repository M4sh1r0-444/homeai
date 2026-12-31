import { useEffect, useState } from 'react';
import { devicesApi } from '../api/devices';
import { useDevices } from '../stores/deviceStore';

const FAULTS = [
  ['offline', '模拟离线'],
  ['fail', '模拟失败'],
  ['slow', '模拟慢响应'],
  ['none', '清除模拟故障'],
];

export function FaultControls({ device, inPopover = false }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const ingest = useDevices((state) => state.ingestDevice);

  useEffect(() => {
    setMessage('');
  }, [device.id]);

  async function inject(kind) {
    setBusy(true);
    setMessage('');
    try {
      const result = await devicesApi.fault(device.id, kind, kind === 'none' ? 0 : 60);
      ingest(result.device);
      setMessage(result.kind === 'none' ? '模拟故障已清除' : '模拟故障已启用，持续60秒');
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  if (inPopover) {
    return (
      <div className="fault-popover">
        <div className="pop-title">演示故障注入（管理员）</div>
        {FAULTS.map(([kind, label]) => (
          <button key={kind} type="button" disabled={busy} onClick={() => inject(kind)}>
            {label}
          </button>
        ))}
        {message && (
          <p role="status" className="fault-msg">
            {message}
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="fault-inline">
      <span className="fault-inline-label">演示故障注入</span>
      <div className="fault-inline-actions">
        {FAULTS.map(([kind, label]) => (
          <button
            key={kind}
            type="button"
            className="btn-text muted"
            disabled={busy}
            onClick={() => inject(kind)}
          >
            {label}
          </button>
        ))}
      </div>
      {message && (
        <span role="status" className="fault-msg-inline">
          {message}
        </span>
      )}
    </div>
  );
}
