import { useAuth } from '../stores/authStore';
import { useDevices } from '../stores/deviceStore';
import { CapabilityControl, showValue } from './DeviceControl';
import { StateSummary } from './StateSummary';
import { LeaseStatus } from './LeaseStatus';
import { FaultControls } from './FaultControls';
import { InfoTip } from './InfoTip';
import { Popover } from './Popover';

function formatTime(value, fallback) {
  return value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) : fallback;
}

export function DevicePanel({ device, onHistory, showFaultPopover = false }) {
  const types = useDevices((state) => state.types);
  const admin = useAuth((state) => state.user?.role === 'admin');

  if (!device) return <p className="muted">请选择设备。</p>;

  const capabilities = (types[device.deviceTypeId]?.capabilities || [])
    .slice()
    .sort((a, b) => Number(b.dataType === 'boolean') - Number(a.dataType === 'boolean'));
  const primary = capabilities.find((cap) => cap.dataType === 'boolean')?.key ?? Object.keys(device.state)[0];
  const online = !device.archived && device.online && !device.stale;
  const statusLabel = device.archived
    ? '已归档 · 仅可查询历史'
    : online
      ? '在线'
      : '离线 / 最后确认值';
  const metaTip = `状态版本 v${device.stateVersion} · 状态更新：${formatTime(device.updatedAt, '未知')} · 最近在线：${formatTime(device.lastSeenAt, '尚无在线报告')}`;

  return (
    <div className="device-panel">
      <div className="insp-head">
        <div className="insp-title">
          <h3 className="insp-name">{device.name}</h3>
          <InfoTip align="right" icon="ⓘ" text={metaTip} />
        </div>
        {showFaultPopover && admin && !device.archived && (
          <Popover trigger="模拟 ▾">
            <FaultControls device={device} inPopover />
          </Popover>
        )}
      </div>

      <div className="insp-sub">
        <span className="status-dot">
          <span className={`dot ${online ? '' : 'muted'}`} />
          <span>{statusLabel}</span>
        </span>
        <span className="insp-sep" aria-hidden="true">
          ·
        </span>
        <span className="insp-primary" data-testid="panel-power">
          {showValue(device.state[primary])}
        </span>
      </div>

      <StateSummary device={device} testId="panel-confirmed" quiet />

      {!device.archived && capabilities.length > 0 && (
        <div className="cap-list">
          {capabilities.map((cap) =>
            cap.writable ? (
              <CapabilityControl key={`${device.id}/${cap.key}`} device={device} capability={cap} />
            ) : (
              <div key={cap.key} className="cap-row cap-readonly">
                <span className="cap-label">{cap.label}</span>
                <span className="cap-val">
                  {showValue(device.state[cap.key])}
                  {cap.unit || ''}
                </span>
              </div>
            )
          )}
        </div>
      )}

      {!capabilities.length && <p className="hint">能力元数据暂不可用，请重试读取。</p>}

      <div className="insp-foot">
        <LeaseStatus device={device} />
        {onHistory && (
          <button
            type="button"
            className="btn-text muted insp-history-btn"
            aria-label="查看历史"
            onClick={onHistory}
          >
            查看历史 →
          </button>
        )}
      </div>
    </div>
  );
}
