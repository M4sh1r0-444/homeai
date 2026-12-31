import { useState } from 'react';
import { useDevices } from '../stores/deviceStore';
import { InfoTip } from './InfoTip';

const STATUS_LABELS = {
  pending: '已受理，等待执行',
  sent: '已下发，等待确认',
  success: '执行成功',
  failed: '设备执行失败',
  timeout: '等待确认超时',
  skipped: '动作已跳过',
  cancelled: '已取消',
  rejected: '请求未受理',
};

function dotTone(status) {
  if (status === 'success') return '';
  if (status === 'failed' || status === 'rejected') return 'danger';
  if (status === 'cancelled') return 'muted';
  return 'warn';
}

function textTone(status) {
  if (status === 'success') return 'ok-text';
  if (status === 'failed' || status === 'rejected') return 'error';
  if (status === 'cancelled') return 'muted';
  return 'warn-text';
}

function NoticeRow({ item, asListItem = false }) {
  const Tag = asListItem ? 'li' : 'div';
  const shortId = item.requestId ? item.requestId.slice(0, 8) : '';
  return (
    <Tag className="cmd-item" data-testid="command-feedback">
      <span className={`dot ${dotTone(item.status)}`} />
      <strong className={`cmd-status ${textTone(item.status)}`}>
        {STATUS_LABELS[item.status] || item.status}
      </strong>
      <span className="cmd-cap">{item.capability}</span>
      {item.requestId && (
        <InfoTip align="left" text={item.requestId}>
          <code className="cmd-id">{shortId}</code>
        </InfoTip>
      )}
      {(item.errorCode || item.message) && (
        <span className="error cmd-err">{item.message || item.errorCode}</span>
      )}
    </Tag>
  );
}

export function CommandFeedback({ compact = false }) {
  const store = useDevices();
  const [expanded, setExpanded] = useState(false);

  if (!store.notices.length) {
    return (
      <div className={`cmd-strip cmd-empty${compact ? ' is-compact' : ''}`}>
        <button type="button" className="btn-text muted" onClick={store.queryPending}>
          查询未完成命令
        </button>
      </div>
    );
  }

  const [latest, ...rest] = store.notices;

  return (
    <section className={`cmd-strip${compact ? ' is-compact' : ''}`} aria-label="命令反馈">
      <div className="cmd-bar">
        <NoticeRow item={latest} />
        <div className="cmd-actions">
          {rest.length > 0 && (
            <button
              type="button"
              className="btn-text muted"
              aria-expanded={expanded}
              onClick={() => setExpanded((v) => !v)}
            >
              {expanded ? '收起' : `展开全部（${store.notices.length}）`}
            </button>
          )}
          <button type="button" className="btn-text muted" onClick={store.queryPending}>
            查询未完成命令
          </button>
        </div>
      </div>
      {expanded && rest.length > 0 && (
        <ul className="cmd-history">
          {rest.map((item) => (
            <NoticeRow key={item.requestId} item={item} asListItem />
          ))}
        </ul>
      )}
    </section>
  );
}
