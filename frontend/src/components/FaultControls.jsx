import { useState } from 'react';
import { devicesApi } from '../api/devices';
import { useDevices } from '../stores/deviceStore';

export function FaultControls({device}) {
  const [busy, setBusy] = useState(false), [message, setMessage] = useState('');
  const ingest = useDevices(state => state.ingestDevice);
  async function inject(kind) {
    setBusy(true); setMessage('');
    try {
      const result = await devicesApi.fault(device.id, kind, kind === 'none' ? 0 : 60);
      ingest(result.device);
      setMessage(result.kind === 'none' ? '模拟故障已清除' : '模拟故障已启用，持续60秒');
    } catch (error) { setMessage(error.message); }
    finally { setBusy(false); }
  }
  return <div className="fault-controls"><h3>模拟器 · 故障注入</h3><p className="hint">仅演示环境管理员可操作。</p><div className="fault-buttons">{[['offline', '模拟离线'], ['fail', '模拟失败'], ['slow', '模拟慢响应'], ['none', '清除模拟故障']].map(([kind, name]) => <button className="small secondary" disabled={busy} key={kind} onClick={() => inject(kind)}>{name}</button>)}</div>{message && <p role="status" className="hint">{message}</p>}</div>;
}
