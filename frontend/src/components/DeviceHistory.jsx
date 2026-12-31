import { useEffect, useRef, useState } from 'react';
import { useDevices } from '../stores/deviceStore';
import { historyApi } from '../api/history';
import { showValue } from './DeviceControl';
import { InfoTip } from './InfoTip';

const local = (value) =>
  new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    fractionalSecondDigits: 3,
    hour12: false,
  }).format(new Date(value));

const iso = (value) =>
  value ? new Date(`${value.length === 16 ? value + ':00' : value}+08:00`).toISOString() : '';

function toLocalInput(ms) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Asia/Shanghai',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    })
      .formatToParts(new Date(ms))
      .map((p) => [p.type, p.value]),
  );
  const hour = parts.hour === '24' ? '00' : parts.hour;
  return `${parts.year}-${parts.month}-${parts.day}T${hour}:${parts.minute}`;
}

export function DeviceHistory({ device }) {
  const type = useDevices((state) => state.types[device.deviceTypeId]);
  const capabilities = type?.capabilities || [];
  const [expanded, setExpanded] = useState(false);
  const [key, setKey] = useState('');
  const [range, setRange] = useState({ start: '', end: '' });
  const [draft, setDraft] = useState({ start: '', end: '' });
  const [page, setPage] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const lastQueryKey = useRef('');

  const capability =
    capabilities.find((cap) => cap.key === key) ||
    capabilities.find((cap) => cap.dataType === 'number') ||
    capabilities[0];
  const capKey = capability?.key;

  useEffect(() => {
    if (!expanded || !capKey) return;
    let active = true;
    const queryKey = `${device.id}|${capKey}|${range.start}|${range.end}|${page ?? 'latest'}|${retry}`;
    const isForeground = queryKey !== lastQueryKey.current;
    lastQueryKey.current = queryKey;

    if (isForeground) {
      setLoading(true);
      setError('');
    }

    async function fetchLogs() {
      const targetPage = page ?? 1;
      const first = await historyApi.logs(device.id, { capability: capKey, ...range, page: targetPage });
      if (page === null && first.total > first.pageSize) {
        const lastPage = Math.max(1, Math.ceil(first.total / first.pageSize));
        return historyApi.logs(device.id, { capability: capKey, ...range, page: lastPage });
      }
      return first;
    }

    fetchLogs()
      .then((value) => {
        if (!active) return;
        setError('');
        setResult((prev) => {
          if (
            prev &&
            prev.page === value.page &&
            prev.total === value.total &&
            prev.items.length === value.items.length &&
            prev.items[0]?.id === value.items[0]?.id &&
            prev.items.at(-1)?.id === value.items.at(-1)?.id
          ) {
            return prev;
          }
          return value;
        });
      })
      .catch((e) => {
        if (active && isForeground) setError(e.message);
      })
      .finally(() => {
        if (active && isForeground) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [expanded, device.id, device.stateVersion, capKey, range, page, retry]);

  const rows = result?.items || [];
  const currentPage = result?.page || page || 1;
  const pageSize = result?.pageSize || 50;
  const totalPages = Math.max(1, Math.ceil((result?.total || 0) / pageSize));
  const numeric = capability?.dataType === 'number';
  const numbers = rows.filter(
    (row) => typeof row.value === 'number' && Number.isFinite(row.value),
  );
  const min = numbers.length ? Math.min(...numbers.map((row) => row.value)) : 0;
  const max = numbers.length ? Math.max(...numbers.map((row) => row.value)) : 1;
  const pad = min === max ? capability?.step || 1 : 0;
  const t0 = numbers.length ? Date.parse(numbers[0].at) : 0;
  const t1 = numbers.length ? Date.parse(numbers.at(-1).at) : 1;
  const x = (row) => 44 + (t1 === t0 ? 0.5 : (Date.parse(row.at) - t0) / (t1 - t0)) * 500;
  const y = (row) => 172 - ((row.value - min + pad) / (max - min + 2 * pad)) * 152;

  function applyRange(event) {
    event.preventDefault();
    try {
      const value = { start: iso(draft.start), end: iso(draft.end) };
      if (value.start && value.end && value.start > value.end) {
        throw new Error('开始时间不能晚于结束时间');
      }
      setRange(value);
      setPage(null);
    } catch (e) {
      setError(e.message);
    }
  }

  function quickRange(hours) {
    const startMs = Date.now() - hours * 3600 * 1000;
    const startStr = toLocalInput(startMs);
    setDraft({ start: startStr, end: '' });
    setRange({ start: new Date(startMs).toISOString(), end: '' });
    setPage(null);
  }

  function clearRange() {
    setDraft({ start: '', end: '' });
    setRange({ start: '', end: '' });
    setPage(null);
  }

  return (
    <section className="history">
      <div className="block-head history-head">
        <div className="history-title">
          <h2>状态历史</h2>
          <InfoTip text="真实确认值变化记录（上海时间），默认展示最新一页，不补造数据；传感数值按死区降噪记录。" />
        </div>
        <div className="row-actions">
          {expanded && capability && (
            <select
              className="history-cap-select"
              aria-label="历史能力"
              value={capKey}
              onChange={(e) => {
                setKey(e.target.value);
                setPage(null);
              }}
            >
              {capabilities.map((cap) => (
                <option key={cap.key} value={cap.key}>
                  {cap.label}
                  {cap.unit ? ` (${cap.unit})` : ''}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            className="btn-text accent"
            aria-expanded={expanded}
            aria-label={expanded ? '收起状态历史' : '展开状态历史'}
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? '收起 ▴' : '展开 ▾'}
          </button>
        </div>
      </div>

      {!expanded ? null : capability ? (
        <>
          <form className="history-filters" onSubmit={applyRange}>
            <input
              aria-label="历史开始时间"
              type="datetime-local"
              value={draft.start}
              onChange={(e) => setDraft({ ...draft, start: e.target.value })}
            />
            <span className="history-range-sep" aria-hidden="true">
              –
            </span>
            <input
              aria-label="历史结束时间"
              type="datetime-local"
              value={draft.end}
              onChange={(e) => setDraft({ ...draft, end: e.target.value })}
            />
            <button type="submit" className="btn-text accent">
              查询历史
            </button>
            <button type="button" className="btn-text muted" onClick={() => quickRange(1)}>
              近 1 小时
            </button>
            <button type="button" className="btn-text muted" onClick={() => quickRange(24)}>
              近 24 小时
            </button>
            <button type="button" className="btn-text muted" onClick={clearRange}>
              全部时间
            </button>
          </form>

          {loading ? (
            <p className="muted" data-testid="history-loading">
              正在读取真实历史…
            </p>
          ) : error ? (
            <div className="inline-alert" role="alert">
              <span>{error}</span>
              <button
                type="button"
                className="btn-text accent"
                onClick={() => setRetry(retry + 1)}
              >
                重试历史
              </button>
            </div>
          ) : !rows.length ? (
            <p data-testid="history-empty" className="muted">
              暂无状态变化。当前能力或时间区间内没有真实记录。
            </p>
          ) : (
            <>
              {numeric && numbers.length > 0 && (
                <>
                  <svg
                    className="history-chart"
                    data-testid="history-chart"
                    viewBox="0 0 560 210"
                    role="img"
                    aria-label={`${capability.label}真实历史折线图`}
                  >
                    <line
                      x1="44"
                      y1="20"
                      x2="544"
                      y2="20"
                      stroke="rgba(28, 38, 48, 0.06)"
                      strokeWidth="1"
                      strokeDasharray="2 3"
                    />
                    <line
                      x1="44"
                      y1="96"
                      x2="544"
                      y2="96"
                      stroke="rgba(28, 38, 48, 0.05)"
                      strokeWidth="1"
                      strokeDasharray="2 3"
                    />
                    <line
                      x1="44"
                      y1="172"
                      x2="544"
                      y2="172"
                      stroke="rgba(28, 38, 48, 0.14)"
                      strokeWidth="1"
                    />
                    <text x="36" y="24" textAnchor="end">
                      {showValue(max + pad)}
                    </text>
                    <text x="36" y="175" textAnchor="end">
                      {showValue(min - pad)}
                    </text>
                    <polyline
                      points={numbers.map((row) => `${x(row)},${y(row)}`).join(' ')}
                      fill="none"
                      stroke="#3b556e"
                      strokeWidth="2"
                      strokeLinejoin="round"
                      strokeLinecap="round"
                    />
                    {numbers.map((row) => (
                      <circle
                        key={row.id}
                        data-log-id={row.id}
                        cx={x(row)}
                        cy={y(row)}
                        r="4"
                        fill="#d4a24c"
                      >
                        <title>
                          {local(row.at)}：{showValue(row.value)}
                          {capability.unit || ''}
                        </title>
                      </circle>
                    ))}
                    {numbers.length === 1 ? (
                      <text x="294" y="196" textAnchor="middle">
                        {local(numbers[0].at)}
                      </text>
                    ) : (
                      <>
                        <text x="44" y="196">
                          {local(numbers[0].at)}
                        </text>
                        <text x="544" y="196" textAnchor="end">
                          {local(numbers.at(-1).at)}
                        </text>
                      </>
                    )}
                  </svg>
                  {numbers.length === 1 && (
                    <p className="hint history-note">仅一条真实记录，尚不能形成趋势。</p>
                  )}
                </>
              )}

              <div className="table-scroll">
                <table className="table-hairline" data-testid="history-events">
                  <thead>
                    <tr>
                      <th>确认时间</th>
                      <th>能力 / 值</th>
                      <th>状态版本</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.id} data-log-id={row.id}>
                        <td>{local(row.at)}</td>
                        <td>
                          {capability.label}：{showValue(row.value)}
                          {capability.unit || ''}
                        </td>
                        <td className="muted">{row.stateVersion}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="history-pager">
                <button
                  type="button"
                  className="btn-text muted"
                  disabled={currentPage <= 1}
                  onClick={() => setPage(currentPage - 1)}
                >
                  上一页历史
                </button>
                <span className="muted">
                  第 {currentPage} / {totalPages} 页 · 共 {result.total} 条
                </span>
                <button
                  type="button"
                  className="btn-text muted"
                  disabled={currentPage >= totalPages}
                  onClick={() => setPage(currentPage + 1)}
                >
                  下一页历史
                </button>
                {currentPage < totalPages && (
                  <button
                    type="button"
                    className="btn-text accent"
                    onClick={() => setPage(null)}
                  >
                    最新
                  </button>
                )}
              </div>
            </>
          )}
        </>
      ) : (
        <p className="muted">能力元数据尚不可用，无法选择历史。</p>
      )}
    </section>
  );
}
