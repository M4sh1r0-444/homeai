import { useEffect, useId, useState } from 'react';
import { assistant } from '../api/assistant';
import { AIConfigPanel } from '../components/AIConfigPanel';
import { showValue } from '../components/DeviceControl';
import { InfoTip } from '../components/InfoTip';
import { isTurnWaiting, useAssistant } from '../stores/assistantStore';
import { useAuth } from '../stores/authStore';
import { useSpace } from '../stores/spaceStore';
import './assistant.css';

const labels = {
  pending: '排队中',
  running: '执行中',
  sent: '已下发',
  success: '成功',
  failed: '失败',
  timeout: '超时',
  skipped: '已跳过',
  cancelled: '已取消',
  partial: '部分成功',
};

const reasons = {
  manual_override: '手动接管中',
  device_offline: '设备离线',
  device_archived: '设备已归档',
  superseded: '已被新操作替代',
  lease_expired: '接管已到期',
  expired: '动作已过期',
  simulation_paused: '仿真已暂停',
  invalid_readings: '传感器读数无效',
  away_someone_home: '仍有人在家',
  away_presence_unknown: '无法确认全屋无人',
  literal: '',
  binding_invalid: '绑定失效',
  condition_not_met: '条件未满足',
};

const sourceNames = {
  personal: '个人',
  global: '全局',
  env: '环境',
  none: '本地',
};

const STARTERS = [
  {
    label: '重排布局',
    prompt: '你调整一下整个客厅的布局，让他看起来更合理，可以移动家具或调整墙壁长度，但不要增删',
    requiredOp: 'move_furniture',
  },
  {
    label: '管理场景',
    prompt: '创建一个观影模式：把客厅灯亮度调到20%，把窗帘开合0%',
    requiredOp: 'create_scene',
  },
  {
    label: '扩建空间',
    prompt: '在客厅右侧加一个300×300的书房，并在书房加一盏吸顶灯',
    requiredOp: 'add_room',
  },
  {
    label: '设备控制',
    prompt: '把客厅空调调到26度，把窗帘开合50%',
    requiredOp: 'control_device',
  },
  {
    label: '执行场景',
    prompt: '执行回家模式',
    requiredOp: 'run_scene',
  },
];

const active = (status) => ['pending', 'sent', 'running'].includes(status);

const formatClock = (iso) =>
  new Date(iso).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

function tone(status) {
  if (status === 'success') return 'nl-tone-ok';
  if (status === 'failed' || status === 'timeout') return 'nl-tone-danger';
  if (status === 'partial') return 'nl-tone-warn';
  if (active(status)) return 'nl-tone-accent';
  return 'nl-tone-muted';
}

function SpaceDiffPreview({ currentDoc, change }) {
  const arrowId = useId();
  if (!change) return null;
  const pad = 30;
  const w = Math.max(change.afterWidthCm, change.beforeWidthCm, 100);
  const h = Math.max(change.afterHeightCm, change.beforeHeightCm, 100);
  const existingRooms = currentDoc?.rooms || [];
  const existingWalls = currentDoc?.walls || [];
  const existingObjects = currentDoc?.objects || [];
  const movedIds = new Set((change.furnitureMoved || []).map((m) => m.id));
  const updatedWallIds = new Set((change.wallsUpdated || []).map((wu) => wu.id));
  const resizedRoomMap = new Map((change.roomsResized || []).map((rr) => [rr.id, rr.after]));

  return (
    <div className="ai-space-diff">
      <div className="ai-space-diff-head">
        <span className="block-title">
          <span>空间变更示意</span>
          <InfoTip text="虚线表示原位置/原墙体，箭头表示移动路径，绿框表示新位置或新增家具，灰蓝实线表示对齐后的墙体或新房间。" />
        </span>
        <span className="muted">
          {change.expanded
            ? `${change.beforeWidthCm}×${change.beforeHeightCm} → ${change.afterWidthCm}×${change.afterHeightCm} cm`
            : `${change.afterWidthCm}×${change.afterHeightCm} cm`}
        </span>
      </div>
      <svg
        className="ai-space-svg"
        viewBox={`${-pad} ${-pad} ${w + pad * 2} ${h + pad * 2}`}
        role="img"
        aria-label="空间布局变更预览图"
      >
        <defs>
          <marker
            id={arrowId}
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#3b556e" />
          </marker>
        </defs>

        <rect x={0} y={0} width={w} height={h} fill="#f7f9fb" />

        {change.expanded && (
          <rect
            x={0}
            y={0}
            width={change.beforeWidthCm}
            height={change.beforeHeightCm}
            fill="none"
            stroke="rgba(28,38,48,0.28)"
            strokeDasharray="12 8"
            strokeWidth={2}
          />
        )}

        {existingRooms.map((r) => {
          const cur = resizedRoomMap.get(r.id) || r;
          const isResized = resizedRoomMap.has(r.id);
          return (
            <g key={r.id}>
              {isResized && (
                <rect
                  x={r.xCm - r.widthCm / 2}
                  y={r.yCm - r.depthCm / 2}
                  width={r.widthCm}
                  height={r.depthCm}
                  fill="none"
                  stroke="rgba(89,105,120,0.4)"
                  strokeDasharray="8 6"
                  strokeWidth={2}
                />
              )}
              <rect
                x={cur.xCm - cur.widthCm / 2}
                y={cur.yCm - cur.depthCm / 2}
                width={cur.widthCm}
                height={cur.depthCm}
                fill="#ffffff"
                stroke={isResized ? '#3b556e' : 'rgba(28,38,48,0.14)'}
                strokeWidth={isResized ? 3 : 1.5}
              />
              <text
                x={cur.xCm}
                y={cur.yCm - cur.depthCm / 2 + 24}
                textAnchor="middle"
                fontSize={18}
                fill="#8f9eab"
              >
                {cur.name}
              </text>
            </g>
          );
        })}

        {existingWalls
          .filter((wl) => !updatedWallIds.has(wl.id))
          .map((wl) => (
            <line
              key={wl.id}
              x1={wl.start.xCm}
              y1={wl.start.yCm}
              x2={wl.end.xCm}
              y2={wl.end.yCm}
              stroke="rgba(28,38,48,0.3)"
              strokeWidth={6}
              strokeLinecap="round"
            />
          ))}

        {(change.wallsUpdated || []).map((wu) => (
          <g key={wu.id}>
            <line
              x1={wu.fromStart.xCm}
              y1={wu.fromStart.yCm}
              x2={wu.fromEnd.xCm}
              y2={wu.fromEnd.yCm}
              stroke="rgba(184,84,80,0.38)"
              strokeDasharray="10 6"
              strokeWidth={5}
              strokeLinecap="round"
            />
            <line
              x1={wu.toStart.xCm}
              y1={wu.toStart.yCm}
              x2={wu.toEnd.xCm}
              y2={wu.toEnd.yCm}
              stroke="#3b556e"
              strokeWidth={7}
              strokeLinecap="round"
            />
          </g>
        ))}

        {existingObjects
          .filter((o) => !movedIds.has(o.id))
          .map((o) => (
            <g key={o.id}>
              <rect
                x={o.xCm - o.widthCm / 2}
                y={o.yCm - o.depthCm / 2}
                width={o.widthCm}
                height={o.depthCm}
                transform={`rotate(${o.rotationDeg || 0} ${o.xCm} ${o.yCm})`}
                fill="rgba(89,105,120,0.14)"
                stroke="rgba(89,105,120,0.36)"
                strokeWidth={1.5}
              />
              <text x={o.xCm} y={o.yCm + 5} textAnchor="middle" fontSize={13} fill="#596978">
                {o.name}
              </text>
            </g>
          ))}

        {(change.furnitureMoved || []).map((m) => (
          <g key={m.id}>
            <rect
              x={m.fromXCm - m.widthCm / 2}
              y={m.fromYCm - m.depthCm / 2}
              width={m.widthCm}
              height={m.depthCm}
              transform={`rotate(${m.fromRotationDeg || 0} ${m.fromXCm} ${m.fromYCm})`}
              fill="rgba(143,158,171,0.1)"
              stroke="rgba(89,105,120,0.45)"
              strokeDasharray="6 4"
              strokeWidth={1.8}
            />
            <line
              x1={m.fromXCm}
              y1={m.fromYCm}
              x2={m.toXCm}
              y2={m.toYCm}
              stroke="#3b556e"
              strokeWidth={2.2}
              strokeDasharray="5 4"
              markerEnd={`url(#${arrowId})`}
            />
            <rect
              x={m.toXCm - m.widthCm / 2}
              y={m.toYCm - m.depthCm / 2}
              width={m.widthCm}
              height={m.depthCm}
              transform={`rotate(${m.toRotationDeg || 0} ${m.toXCm} ${m.toYCm})`}
              fill="rgba(74,133,110,0.26)"
              stroke="#4a856e"
              strokeWidth={2.8}
            />
            <text
              x={m.toXCm}
              y={m.toYCm + 5}
              textAnchor="middle"
              fontSize={14}
              fontWeight="600"
              fill="#1f4939"
            >
              {m.name}
            </text>
          </g>
        ))}

        {(change.roomsAdded || []).map((item) => {
          const r = item.room;
          return (
            <g key={r.id}>
              <rect
                x={r.xCm - r.widthCm / 2}
                y={r.yCm - r.depthCm / 2}
                width={r.widthCm}
                height={r.depthCm}
                fill="rgba(59,85,110,0.1)"
                stroke="#3b556e"
                strokeDasharray="10 6"
                strokeWidth={3}
              />
              <text
                x={r.xCm}
                y={r.yCm - r.depthCm / 2 + 28}
                textAnchor="middle"
                fontSize={18}
                fontWeight="600"
                fill="#2d4358"
              >
                + {r.name} ({r.widthCm}×{r.depthCm})
              </text>
            </g>
          );
        })}

        {(change.furnitureAdded || []).map((item) => {
          const o = item.object;
          return (
            <g key={o.id}>
              <rect
                x={o.xCm - o.widthCm / 2}
                y={o.yCm - o.depthCm / 2}
                width={o.widthCm}
                height={o.depthCm}
                transform={`rotate(${o.rotationDeg || 0} ${o.xCm} ${o.yCm})`}
                fill="rgba(74,133,110,0.28)"
                stroke="#4a856e"
                strokeWidth={2.8}
              />
              <text
                x={o.xCm}
                y={o.yCm + 6}
                textAnchor="middle"
                fontSize={15}
                fontWeight="600"
                fill="#1f4939"
              >
                + {o.name}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function AgentSteps({ trace, preview, isLatest }) {
  if (!trace) return null;
  const usage = trace.usage;
  const stats = trace.contextStats;
  const denied = Boolean(preview.permissionDenied);
  const parserTone = denied
    ? 'nl-tone-danger'
    : preview.parser === 'llm'
      ? 'nl-tone-accent'
      : preview.fallbackReason
        ? 'nl-tone-warn'
        : 'nl-tone-muted';
  const badgeText = denied
    ? '权限拦截'
    : isLatest
      ? preview.parser === 'llm'
        ? '大模型解析'
        : preview.fallbackReason
          ? '关键词降级'
          : '关键词解析'
      : preview.parser === 'llm'
        ? '大模型'
        : '关键词';

  return (
    <details className="agent-steps" data-testid={isLatest ? 'ai-trace' : undefined}>
      <summary>
        <span className="agent-steps-left">
          <strong className="agent-role-tag">AI</strong>
          <span className="muted">
            {trace.parser === 'llm'
              ? `${trace.model || '模型'} · ${trace.latencyMs} ms${usage?.totalTokens != null ? ` · ${usage.totalTokens} tokens` : ''}`
              : `${stats.rooms} 房间 / ${stats.devices} 设备`}
          </span>
        </span>
        <span className={`nl-badge ${parserTone}`}>{badgeText}</span>
      </summary>
      <div className="ai-trace-body">
        <div className="agent-tool-chain">
          <div className="agent-tool-item">
            <code>read_home_context</code>
            <span>
              {stats.rooms} 房间 · {stats.walls ?? 0} 墙体 · {stats.objects ?? 0} 家具 ·{' '}
              {stats.devices} 设备 · {stats.scenes} 场景
            </span>
          </div>
          <div className="agent-tool-item">
            <code>{trace.parser === 'llm' ? 'llm_plan' : 'keyword_fallback'}</code>
            <span>
              {sourceNames[trace.source] || trace.source}
              {trace.model ? ` · ${trace.model}` : ''}
              {trace.latencyMs ? ` · ${trace.latencyMs} ms` : ''}
              {usage?.totalTokens != null
                ? ` · ${usage.promptTokens ?? '-'}/${usage.completionTokens ?? '-'} (${usage.totalTokens})`
                : ''}
            </span>
          </div>
        </div>
        {!!trace.guardrails?.length && (
          <ul className="ai-guardrails">
            {trace.guardrails.map((g, i) => (
              <li key={i}>{g}</li>
            ))}
          </ul>
        )}
        {trace.rawPlan && (
          <pre className="ai-trace-json">{JSON.stringify(trace.rawPlan, null, 2)}</pre>
        )}
      </div>
    </details>
  );
}

function Progress({ turnId, id, actions, initialResult, isLatest }) {
  const [result, setResult] = useState(initialResult || null);
  const [error, setError] = useState('');

  useEffect(() => {
    const done =
      initialResult &&
      !active(initialResult.scene?.status) &&
      !initialResult.commands.some((c) => active(c.status));
    if (done) return;

    let timer;
    let stopped = false;

    async function poll() {
      try {
        const next = await assistant.read(id);
        if (stopped) return;
        setResult(next);
        useAssistant.getState().setJobResult(turnId, next);
        setError('');
        if (!active(next.scene?.status) && !next.commands.some((c) => active(c.status))) return;
      } catch (e) {
        if (!stopped) setError(e.message + '，将继续核对执行结果。');
      }
      if (!stopped) timer = setTimeout(poll, 800);
    }

    poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, turnId]);

  const name = (key) => actions.find((a) => a.deviceId === key)?.device || key;

  return (
    <div className="agent-progress" aria-live="polite">
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!result && <p className="muted">等待设备回执…</p>}
      {result?.scene && (
        <div className="nl-scene">
          <div className="nl-subhead">
            <span>场景执行</span>
            <span className={`nl-badge ${tone(result.scene.status)}`}>
              {labels[result.scene.status] || result.scene.status}
            </span>
          </div>
          {!!result.scene.actions?.length && (
            <div className="nl-list">
              {result.scene.actions.map((a) => {
                const reason = a.reason ? (reasons[a.reason] ?? a.reason) : '';
                return (
                  <div className="nl-row" key={a.actionId}>
                    <span className="nl-row-main">
                      {name(a.deviceId)} · {a.capability || '动态温控'}
                    </span>
                    <span className={`nl-row-status ${tone(a.status)}`}>
                      {labels[a.status] || a.status}
                      {reason ? ` · ${reason}` : ''}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
      {!!result?.commands?.length && (
        <div className="nl-list">
          {result.commands.map((c) => {
            const label =
              actions.find((a) => a.deviceId === c.deviceId && a.capability === c.capability)?.label ||
              c.capability;
            return (
              <div className="nl-row" key={c.requestId}>
                <span className="nl-row-main">
                  {name(c.deviceId)} · {label} · {showValue(c.value)}
                </span>
                <strong
                  className={`nl-row-status ${tone(c.status)}`}
                  data-testid={isLatest ? 'nl-result' : undefined}
                >
                  {labels[c.status] || c.status}
                  {c.errorCode ? ` ${c.errorCode}` : ''}
                </strong>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function AssistantPage({ navigate }) {
  const userId = useAuth((s) => s.user?.id);
  const admin = useAuth((s) => s.user?.role === 'admin');
  const spaceDoc = useSpace((s) => s.document);
  const rooms = useSpace((s) => s.base?.rooms);
  const aiConfig = useAssistant((s) => s.aiConfig);
  const aiPermissions = useAssistant((s) => s.aiPermissions);
  const text = useAssistant((s) => s.text);
  const mode = useAssistant((s) => s.mode);
  const turns = useAssistant((s) => s.turns);
  const busy = useAssistant((s) => s.busy);
  const syncOwner = useAssistant((s) => s.syncOwner);
  const refreshConfig = useAssistant((s) => s.refreshConfig);
  const refreshPermissions = useAssistant((s) => s.refreshPermissions);
  const setAiConfig = useAssistant((s) => s.setAiConfig);
  const setText = useAssistant((s) => s.setText);
  const setMode = useAssistant((s) => s.setMode);
  const clearTurns = useAssistant((s) => s.clearTurns);
  const syncExpired = useAssistant((s) => s.syncExpired);
  const submitPrompt = useAssistant((s) => s.submitPrompt);
  const clarifyTurn = useAssistant((s) => s.clarifyTurn);
  const confirmTurn = useAssistant((s) => s.confirmTurn);
  const cancelTurn = useAssistant((s) => s.cancelTurn);
  const [showConfig, setShowConfig] = useState(false);

  useEffect(() => {
    syncOwner(userId);
    refreshConfig();
    refreshPermissions();
  }, [userId, syncOwner, refreshConfig, refreshPermissions]);

  const allowedOps = aiPermissions?.effectiveAllowedOperations || (admin ? ['control_device', 'run_scene', 'create_scene', 'update_scene', 'delete_scene', 'add_room', 'move_furniture'] : ['control_device', 'run_scene']);
  const canOpenConfig = !aiConfig || aiConfig.canManageGlobal || aiConfig.canManagePersonal !== false;
  const visibleStarters = STARTERS.filter((s) => allowedOps.includes(s.requiredOp)).slice(0, 4);

  const memberScopeSummary = (() => {
    if (admin) return '管理员 · 全部权限';
    const mp = aiPermissions?.memberPolicy;
    if (!mp) return '成员 · 设备控制与场景执行';
    const parts = [];
    if (mp.controlDevice) parts.push('控制设备');
    if (mp.runScene) parts.push('执行场景');
    if (!parts.length) return '成员 · 仅查看（已停用控制）';
    const roomCount = aiPermissions.effectiveAllowedRoomIds?.length || 0;
    return `成员 · ${parts.join(' / ')}${roomCount ? `（限 ${roomCount} 房间）` : ''}`;
  })();

  const permissionTipText = (() => {
    if (admin) {
      return '管理员拥有完整权限：设备控制、创建/编辑/删除场景、调整空间与家具布局、配置全局/个人模型及管理成员权限。';
    }
    const mp = aiPermissions?.memberPolicy;
    const allowed = [];
    const blocked = ['创建/编辑/删除场景', '修改房间/墙体/家具布局', '全局模型配置'];
    if (mp?.controlDevice !== false) allowed.push('控制设备');
    else blocked.unshift('控制设备');
    if (mp?.runScene !== false) allowed.push('执行已有场景');
    else blocked.unshift('执行已有场景');
    if (mp?.personalModelConfig !== false) allowed.push('个人模型 Key');
    else blocked.push('个人模型 Key');
    const roomNames = (aiPermissions?.effectiveAllowedRoomIds || [])
      .map((id) => rooms?.find((r) => r.id === id)?.name)
      .filter(Boolean);
    const roomNote = roomNames.length ? `；可控房间仅限：${roomNames.join('、')}` : '';
    return `当前已授权：${allowed.length ? allowed.join('、') : '无'}${roomNote}。已禁止：${blocked.join('、')}（越权指令将被后端直接拦截）。`;
  })();

  const latest = turns[turns.length - 1] || null;
  const latestWaiting = isTurnWaiting(latest);
  const locked = busy || latestWaiting || Boolean(latest?.retry);

  useEffect(() => {
    if (!latestWaiting || busy || !latest?.preview?.expiresAt) return;
    const delay = Math.max(0, Date.parse(latest.preview.expiresAt) - Date.now());
    const timer = setTimeout(syncExpired, delay);
    return () => clearTimeout(timer);
  }, [latest, latestWaiting, busy, syncExpired]);

  function inspectSpace(group, id) {
    if (group && id) useSpace.getState().select(group, id);
    navigate?.('/home');
  }

  return (
    <div className="agent-page">
      <div className="agent-bar">
        <h2 className="sr-only">家庭助手</h2>
        <div className="agent-bar-meta">
          <span className="status-dot" data-testid="assistant-model-status">
            <span className={`dot ${aiConfig?.configured ? '' : 'muted'}`} />
            {aiConfig?.configured
              ? `${aiConfig.activeModel} · ${sourceNames[aiConfig.activeSource]}`
              : '未配置模型 · 本地关键词'}
          </span>
          <span className="agent-perm-meta" data-testid="assistant-role-scope">
            <span className="muted">{memberScopeSummary}</span>
            <InfoTip text={permissionTipText} />
          </span>
        </div>
        <div className="agent-bar-actions">
          {!!turns.length && (
            <button
              type="button"
              className="btn-text muted"
              disabled={busy}
              onClick={clearTurns}
            >
              清空对话
            </button>
          )}
          {admin && (
            <button
              type="button"
              className="btn-text muted"
              onClick={() => navigate?.('/settings', { settingsTab: 'permissions' })}
            >
              权限管理
            </button>
          )}
          {canOpenConfig && (
            <button
              type="button"
              className={`btn-text ${showConfig ? 'active' : 'accent'}`}
              onClick={() => setShowConfig((v) => !v)}
            >
              {showConfig ? '收起模型配置' : '配置模型'}
            </button>
          )}
        </div>
      </div>

      {showConfig && canOpenConfig && (
        <div className="ai-inline-config">
          <AIConfigPanel compact onChanged={setAiConfig} />
        </div>
      )}

      <div className="agent-thread" role="log" aria-live="polite">
        {!turns.length && (
          <div className="agent-starter-list">
            {visibleStarters.map((item) => (
              <button
                key={item.label}
                type="button"
                className="btn-text agent-starter-row"
                disabled={locked}
                onClick={() => setText(item.prompt)}
              >
                <span className="agent-starter-tag">{item.label}</span>
                <span className="agent-starter-text">{item.prompt}</span>
              </button>
            ))}
          </div>
        )}

        {turns.map((turn, idx) => {
          const isLatest = idx === turns.length - 1;
          const p = turn.preview;
          const waiting = isTurnWaiting(turn);
          const intent = p?.intents?.[p.clarificationIndex];
          const sc = p?.spaceChange;

          return (
            <article className="agent-turn" key={turn.id}>
              <div className="agent-user-row">
                <span className="agent-user-meta">我 · {formatClock(turn.createdAt)}</span>
                <p className="agent-user-text">{turn.userText}</p>
              </div>

              <div className="agent-ai-row">
                {turn.pending && (
                  <p className="agent-thinking">
                    <span className="dot warn" />
                    <span>规划中…</span>
                  </p>
                )}

                {p && (
                  <>
                    <AgentSteps trace={p.trace} preview={p} isLatest={isLatest} />

                    {p.fallbackReason && (
                      <p className="nl-fallback">
                        降级原因：{p.fallbackReason}，本次使用本地关键词。
                      </p>
                    )}

                    {(() => {
                      const statusText =
                        turn.notice ||
                        (turn.outcome
                          ? turn.outcome.summary
                          : turn.job
                            ? '已受理，请查看逐项执行结果。'
                            : p.reason);
                      const replyText = p.reply || p.summary;
                      return (
                        <>
                          {replyText && replyText !== statusText && (
                            <p className="agent-reply">{replyText}</p>
                          )}
                          {statusText && (
                            <p
                              role={p.permissionDenied ? 'alert' : 'status'}
                              className={
                                p.permissionDenied
                                  ? 'error nl-status'
                                  : 'muted nl-status'
                              }
                              data-testid={
                                isLatest && p.permissionDenied
                                  ? 'ai-permission-denied'
                                  : undefined
                              }
                            >
                              {statusText}
                            </p>
                          )}
                        </>
                      );
                    })()}

                    {waiting && intent && (
                      <div className="nl-clarify">
                        <p className="nl-prompt">
                          请选择「{intent.room}
                          {intent.device}」对应的设备
                        </p>
                        <div className="nl-candidates">
                          {p.candidates.map((d) => {
                            const offline = !d.online || d.stale;
                            const roomName =
                              rooms?.find((r) => r.id === d.roomId)?.name || '未分区';
                            return (
                              <button
                                type="button"
                                className="btn-text nl-candidate"
                                key={d.id}
                                disabled={busy || offline}
                                onClick={() => clarifyTurn(turn, d.id)}
                              >
                                <span className="nl-candidate-name">
                                  {roomName} · {d.name}
                                </span>
                                <span className="nl-candidate-meta">
                                  <code>{d.id.slice(-8)}</code>
                                  {offline && <span className="nl-offline">离线</span>}
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {sc && (
                      <div className="ai-preview-open">
                        <SpaceDiffPreview currentDoc={turn.baseDoc || spaceDoc} change={sc} />
                        <div className="nl-list">
                          {(sc.roomsAdded || []).map((item) => (
                            <div className="nl-row nl-row-preview" key={item.room.id}>
                              <span className="nl-row-device">新增房间 · {item.room.name}</span>
                              <span className="nl-row-value">
                                {item.room.widthCm}×{item.room.depthCm} cm
                                {item.wallsAdded ? ` · ${item.wallsAdded} 段墙` : ''}
                              </span>
                              <span className="nl-row-delay">
                                ({item.room.xCm}, {item.room.yCm})
                              </span>
                            </div>
                          ))}
                          {(sc.roomsResized || []).map((rr) => (
                            <div className="nl-row nl-row-preview" key={rr.id}>
                              <span className="nl-row-device">调整房间 · {rr.name}</span>
                              <span className="nl-row-value">
                                {rr.before.widthCm}×{rr.before.depthCm} → {rr.after.widthCm}×
                                {rr.after.depthCm} cm
                              </span>
                              <span className="nl-row-delay">
                                ({rr.after.xCm}, {rr.after.yCm})
                              </span>
                            </div>
                          ))}
                          {(sc.wallsUpdated || []).map((wu) => (
                            <div className="nl-row nl-row-preview" key={wu.id}>
                              <span className="nl-row-device">调整墙体 · W{wu.wallIndex}</span>
                              <span className="nl-row-value">
                                ({wu.toStart.xCm}, {wu.toStart.yCm}) → ({wu.toEnd.xCm},{' '}
                                {wu.toEnd.yCm})
                              </span>
                              <span className="nl-row-delay">
                                原 ({wu.fromStart.xCm},{wu.fromStart.yCm})-({wu.fromEnd.xCm},
                                {wu.fromEnd.yCm})
                              </span>
                            </div>
                          ))}
                          {(sc.furnitureMoved || []).map((m) => (
                            <div className="nl-row nl-row-preview" key={m.id}>
                              <span className="nl-row-device">
                                移动 · {m.roomName || '空间'} · {m.name}
                              </span>
                              <span className="nl-row-value">
                                ({m.fromXCm}, {m.fromYCm}) → ({m.toXCm}, {m.toYCm})
                              </span>
                              <span className="nl-row-delay">
                                {m.fromRotationDeg !== m.toRotationDeg ? `${m.toRotationDeg}°` : ''}
                              </span>
                            </div>
                          ))}
                          {(sc.furnitureAdded || []).map((item) => (
                            <div className="nl-row nl-row-preview" key={item.object.id}>
                              <span className="nl-row-device">
                                新增家具 · {item.roomName || '未分区'} · {item.object.name}
                              </span>
                              <span className="nl-row-value">
                                {item.templateName}
                                {item.createsSmartDevice ? ` · ${item.deviceTypeName}` : ''}
                              </span>
                              <span className="nl-row-delay">
                                ({item.object.xCm}, {item.object.yCm})
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {!!p.sceneDrafts?.length && (
                      <div className="ai-preview-open">
                        {p.sceneDrafts.map((draft, sIdx) => (
                          <div className="ai-scene-draft" key={`${draft.scene.name}-${sIdx}`}>
                            <div className="nl-subhead">
                              <span>
                                新建场景 · <strong>{draft.scene.name}</strong>
                              </span>
                              <span className="muted">
                                接管 {draft.scene.leaseSeconds} 秒 · {draft.actionSummaries.length}{' '}
                                项
                              </span>
                            </div>
                            {!!draft.conditionSummaries?.length && (
                              <p className="muted ai-conds">
                                条件：{draft.conditionSummaries.join(' 且 ')}
                              </p>
                            )}
                            <div className="nl-list">
                              {draft.actionSummaries.map((a, i) => (
                                <div className="nl-row nl-row-preview" key={`${a.deviceId}-${i}`}>
                                  <span className="nl-row-device">
                                    {a.room || '未分区'} · {a.device}
                                  </span>
                                  <strong className="nl-row-value">
                                    {a.label}{' '}
                                    {a.strategyRef
                                      ? '动态温控'
                                      : `${showValue(a.value)}${a.unit || ''}`}
                                  </strong>
                                  <span className="nl-row-delay">
                                    {a.delaySeconds ? `延时 ${a.delaySeconds} 秒` : '即时'}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {!!p.sceneUpdates?.length && (
                      <div className="ai-preview-open">
                        {p.sceneUpdates.map((upd) => (
                          <div className="ai-scene-draft" key={upd.sceneId}>
                            <div className="nl-subhead">
                              <span>
                                编辑场景 · <strong>{upd.scene.name}</strong>
                                {upd.beforeName !== upd.scene.name && (
                                  <span className="muted">（原：{upd.beforeName}）</span>
                                )}
                              </span>
                              <span className="muted">
                                {upd.scene.enabled ? '启用' : '禁用'} · 接管{' '}
                                {upd.scene.leaseSeconds} 秒 · {upd.actionSummaries.length} 项
                              </span>
                            </div>
                            {!!upd.changes?.length && (
                              <p className="muted ai-conds">变更：{upd.changes.join('；')}</p>
                            )}
                            {!!upd.conditionSummaries?.length && (
                              <p className="muted ai-conds">
                                条件：{upd.conditionSummaries.join(' 且 ')}
                              </p>
                            )}
                            <div className="nl-list">
                              {upd.actionSummaries.map((a, i) => (
                                <div className="nl-row nl-row-preview" key={`${a.deviceId}-${i}`}>
                                  <span className="nl-row-device">
                                    {a.room || '未分区'} · {a.device}
                                  </span>
                                  <strong className="nl-row-value">
                                    {a.label}{' '}
                                    {a.strategyRef
                                      ? '动态温控'
                                      : `${showValue(a.value)}${a.unit || ''}`}
                                  </strong>
                                  <span className="nl-row-delay">
                                    {a.delaySeconds ? `延时 ${a.delaySeconds} 秒` : '即时'}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {!!p.sceneDeletes?.length && (
                      <div className="ai-preview-open">
                        <div className="nl-list">
                          {p.sceneDeletes.map((dl) => (
                            <div className="nl-row nl-row-preview" key={dl.sceneId}>
                              <span className="nl-row-device nl-tone-danger">删除场景</span>
                              <strong className="nl-row-value">{dl.name}</strong>
                              <span className="nl-row-delay">
                                {dl.actionCount} 项动作 · 接管 {dl.leaseSeconds} 秒
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {!!p.actions?.length && (
                      <div className="nl-list">
                        {p.actions.map((a, i) => (
                          <div
                            className="nl-row nl-row-preview"
                            key={`${a.deviceId}-${a.capability || a.label}-${i}`}
                          >
                            <span className="nl-row-device">
                              <span>
                                {a.room || '未分区'} · {a.device}
                              </span>
                              {a.deviceId && <InfoTip text={`ID ${a.deviceId.slice(-8)}`} />}
                            </span>
                            <strong className="nl-row-value">
                              {a.label} {a.value === null ? '动态求值' : showValue(a.value)}
                              {a.unit || ''}
                            </strong>
                            <span className="nl-row-delay">
                              {a.delaySeconds ? `延时 ${a.delaySeconds} 秒` : '即时'}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}

                    {waiting && (
                      <div className="nl-actions">
                        {p.status === 'needs_confirmation' && (
                          <button type="button" disabled={busy} onClick={() => confirmTurn(turn)}>
                            确认执行
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn-text muted"
                          disabled={busy}
                          onClick={() => cancelTurn(turn)}
                        >
                          取消
                        </button>
                        <span className="nl-expiry">至 {formatClock(p.expiresAt)} 有效</span>
                      </div>
                    )}

                    {turn.retry && (
                      <div className="nl-actions">
                        <button type="button" disabled={busy} onClick={() => confirmTurn(turn)}>
                          用原请求号重试
                        </button>
                      </div>
                    )}

                    {turn.outcome && (
                      <div
                        className="agent-outcome"
                        data-testid={isLatest ? 'ai-outcome' : undefined}
                      >
                        <span className="status-dot">
                          <span className="dot" />
                          <span className="ok-text">已写入</span>
                        </span>
                        <div className="agent-outcome-links">
                          {turn.outcome.floorplanVersion && (
                            <button
                              type="button"
                              className="btn-text accent"
                              onClick={() =>
                                inspectSpace(
                                  turn.outcome.addedFurniture?.[0]
                                    ? 'objects'
                                    : turn.outcome.addedRooms?.[0]
                                      ? 'rooms'
                                      : null,
                                  turn.outcome.addedFurniture?.[0]?.id ||
                                    turn.outcome.addedRooms?.[0]?.id ||
                                    null,
                                )
                              }
                            >
                              前往平面图 →
                            </button>
                          )}
                          {(!!turn.outcome.createdScenes?.length ||
                            !!turn.outcome.updatedScenes?.length ||
                            !!turn.outcome.deletedSceneNames?.length) && (
                            <button
                              type="button"
                              className="btn-text accent"
                              onClick={() => navigate?.('/scenes')}
                            >
                              前往场景页 →
                            </button>
                          )}
                        </div>
                      </div>
                    )}

                    {turn.job && (
                      <Progress
                        key={turn.job.id}
                        turnId={turn.id}
                        id={turn.job.id}
                        actions={turn.job.actions}
                        initialResult={turn.job.result}
                        isLatest={isLatest}
                      />
                    )}
                  </>
                )}

                {turn.error && (
                  <p className="error nl-alert" role="alert">
                    {turn.error}
                  </p>
                )}
              </div>
            </article>
          );
        })}
      </div>

      <div className="agent-composer">
        <form
          className="nl-bar"
          onSubmit={(e) => {
            e.preventDefault();
            submitPrompt();
          }}
        >
          <select
            className="nl-mode"
            aria-label="解析方式"
            value={mode}
            disabled={locked}
            onChange={(e) => setMode(e.target.value)}
          >
            <option value="auto">自动解析</option>
            <option value="keyword">仅关键词</option>
          </select>
          <input
            className="nl-input"
            aria-label="控制指令"
            maxLength={800}
            placeholder={
              admin
                ? '输入控制、场景或空间调整指令…'
                : '输入设备控制或场景执行指令…'
            }
            disabled={locked}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button
            type="submit"
            className="nl-submit"
            aria-label="发送指令"
            disabled={locked || !text.trim()}
          >
            {busy ? '规划中…' : '发送'}
          </button>
        </form>
      </div>
    </div>
  );
}
