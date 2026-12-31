import { Fragment } from 'react';
import { useDevices } from '../stores/deviceStore';
import { showValue } from './DeviceControl';

export function StateSummary({ device, testId, quiet = false }) {
  const type = useDevices((state) => state.types[device?.deviceTypeId]);
  if (!device) return null;

  const capabilities =
    type?.capabilities || Object.keys(device.state).map((key) => ({ key, label: key }));
  const stale = device.archived || !device.online || device.stale;

  return (
    <div
      className={`state-summary${stale ? ' is-stale' : ''}${quiet ? ' is-quiet' : ''}`}
      data-testid={testId}
    >
      {capabilities.map((cap, index) => (
        <Fragment key={cap.key}>
          {index > 0 && (
            <span className="state-sep" aria-hidden="true">
              ·
            </span>
          )}
          <span data-capability={cap.key}>
            {cap.label}：{showValue(device.state[cap.key])}
            {cap.unit || ''}
          </span>
        </Fragment>
      ))}
    </div>
  );
}
