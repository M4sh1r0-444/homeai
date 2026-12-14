import { useEffect, useState } from 'react';
import { automationApi } from '../api/automation';
import { useDevices } from '../stores/deviceStore';

export function LeaseStatus({ device }) {
  const [now, setNow] = useState(0),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  if (!device?.lease) return <span className="hint">自动控制</span>;
  const seconds = Math.max(0, Math.ceil((Date.parse(device.lease.expiresAt) - (now || Date.now())) / 1000));
  async function resume() {
    setBusy(true);
    setError('');
    try {
      const result = await automationApi.write('/devices/' + device.id + '/resume-auto', {
        requestId: crypto.randomUUID(),
      });
      useDevices.getState().ingestDevice(result.device);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="lease-status">
      <span data-testid="lease-countdown">
        {device.lease.source === 'scene' ? '场景' : '手动'}接管 · 剩余{' '}
        {Math.floor(seconds / 3600)
          .toString()
          .padStart(2, '0')}
        :
        {Math.floor((seconds % 3600) / 60)
          .toString()
          .padStart(2, '0')}
        :{(seconds % 60).toString().padStart(2, '0')}（真实时间）
      </span>{' '}
      <button className="small secondary" disabled={busy} onClick={resume}>
        恢复自动
      </button>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </div>
  );
}
