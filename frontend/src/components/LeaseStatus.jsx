import { useEffect, useState } from 'react';
import { automationApi } from '../api/automation';
import { useDevices } from '../stores/deviceStore';
import { InfoTip } from './InfoTip';

export function LeaseStatus({ device }) {
  const [now, setNow] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const hasLease = !!device?.lease;

  useEffect(() => {
    if (!hasLease) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [hasLease]);

  if (!hasLease) {
    return (
      <div className="lease-row is-auto">
        <span className="muted">自动控制</span>
        <InfoTip text="当前由环境自动规则接管；手动或场景控制后将进入真实时间接管期" />
      </div>
    );
  }

  const currentMs = now ? Math.max(now, Date.now()) : Date.now();
  const seconds = Math.max(0, Math.ceil((Date.parse(device.lease.expiresAt) - currentMs) / 1000));
  const hh = String(Math.floor(seconds / 3600)).padStart(2, '0');
  const mm = String(Math.floor((seconds % 3600) / 60)).padStart(2, '0');
  const ss = String(seconds % 60).padStart(2, '0');
  const source = device.lease.source === 'scene' ? '场景' : '手动';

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
    <div className="lease-wrap">
      <div className="lease-row">
        <InfoTip text="按真实时间倒计时；期间环境自动规则让位，到期或恢复自动后重新求值">
          <span className="lease-countdown" data-testid="lease-countdown">
            {source}接管 · 剩余 {hh}:{mm}:{ss}
          </span>
        </InfoTip>
        <button type="button" className="btn-text accent" disabled={busy} onClick={resume}>
          恢复自动
        </button>
      </div>
      {error && (
        <p role="alert" className="error lease-error">
          {error}
        </p>
      )}
    </div>
  );
}
