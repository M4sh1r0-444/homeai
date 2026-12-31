import { useCallback, useEffect, useState } from 'react';
import { assistant } from '../api/assistant';
import { InfoTip } from './InfoTip';
import { useAssistant } from '../stores/assistantStore';
import { useSpace } from '../stores/spaceStore';
import '../pages/assistant.css';

const HELP_TEXT =
  '管理员固定拥有全部权限；场景增改删、空间与家具布局修改、全局模型配置及权限管理永远仅限管理员，不可下放。普通成员的设备控制、场景执行、个人模型配置与可控房间范围由管理员动态控制，并在规划与执行阶段双重校验，越权请求会被后端拦截并写入审计。';

const formatTime = (iso) =>
  new Date(iso).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });

export function AIPermissionsPanel() {
  const rooms = useSpace((s) => s.document?.rooms || []);
  const setStorePermissions = useAssistant((s) => s.setAiPermissions);
  const [state, setState] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');

  const load = useCallback(async () => {
    setBusy(true);
    setError('');
    try {
      const next = await assistant.getPermissions();
      setState(next);
      setDraft(next.memberPolicy);
      setStorePermissions(next);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }, [setStorePermissions]);

  useEffect(() => {
    load();
  }, [load]);

  const canManage = Boolean(state?.canManage);

  function toggleField(field) {
    if (!canManage || !draft) return;
    setDraft((prev) => ({ ...prev, [field]: !prev[field] }));
    setNote('');
    setError('');
  }

  function toggleRoom(roomId) {
    if (!canManage || !draft) return;
    setDraft((prev) => {
      const has = prev.allowedRoomIds.includes(roomId);
      return {
        ...prev,
        allowedRoomIds: has
          ? prev.allowedRoomIds.filter((id) => id !== roomId)
          : [...prev.allowedRoomIds, roomId],
      };
    });
    setNote('');
    setError('');
  }

  async function save(e) {
    e.preventDefault();
    if (!canManage || !state || !draft) return;
    setBusy(true);
    setError('');
    setNote('');
    try {
      const next = await assistant.savePermissions({
        expectedVersion: state.version,
        memberPolicy: draft,
      });
      setState(next);
      setDraft(next.memberPolicy);
      setStorePermissions(next);
      setNote(`权限策略已保存 v${next.version}，即时生效`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function clearAudit() {
    if (!canManage) return;
    setBusy(true);
    setError('');
    setNote('');
    try {
      const next = await assistant.clearPermissionAudit();
      setState(next);
      setStorePermissions(next);
      setNote('拦截记录已清空');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const toggleKeyMap = {
    control_device: 'controlDevice',
    run_scene: 'runScene',
    manage_personal_model: 'personalModelConfig',
  };

  return (
    <div className="ai-perm-panel" data-testid="ai-permissions-panel">
      <div className="sub-head">
        <div className="block-title">
          <h3>家庭助手权限</h3>
          <InfoTip text={HELP_TEXT} />
        </div>
        {state && (
          <span className="muted">
            v{state.version}
            {state.updatedBy ? ` · ${state.updatedBy}` : ''}
          </span>
        )}
      </div>

      {!state && error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {state && draft && (
        <form onSubmit={save} className="ai-perm-form">
          <div className="table-scroll">
            <table className="ai-perm-table">
              <thead>
                <tr>
                  <th>能力</th>
                  <th>管理员</th>
                  <th>家庭成员</th>
                </tr>
              </thead>
              <tbody>
                {state.capabilities.map((cap) => {
                  const field = toggleKeyMap[cap.key];
                  const checked = field ? Boolean(draft[field]) : cap.memberAllowed;
                  return (
                    <tr key={cap.key}>
                      <td>
                        <span className="block-title">
                          <span>{cap.label}</span>
                          <InfoTip text={cap.description} />
                        </span>
                      </td>
                      <td className="ok-text">允许</td>
                      <td>
                        {cap.configurable && canManage ? (
                          <label className="ai-perm-toggle">
                            <input
                              type="checkbox"
                              aria-label={`成员允许${cap.label}`}
                              disabled={busy}
                              checked={checked}
                              onChange={() => toggleField(field)}
                            />
                            <span className={checked ? 'ok-text' : 'nl-tone-danger'}>
                              {checked ? '允许' : '禁止'}
                            </span>
                          </label>
                        ) : (
                          <span className={checked ? 'ok-text' : cap.configurable ? 'nl-tone-danger' : 'muted'}>
                            {checked ? '允许' : cap.configurable ? '禁止' : '禁止 · 仅管理员'}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="ai-perm-section">
            <div className="sub-head">
              <div className="block-title">
                <h4>成员可控房间范围</h4>
                <InfoTip text="不勾选任何房间表示允许成员控制全部房间；勾选后仅允许成员通过家庭助手控制所选房间内的设备，其他房间设备请求会被拦截。" />
              </div>
              <span className="muted">
                {draft.allowedRoomIds.length
                  ? `仅限 ${draft.allowedRoomIds.length} 个房间`
                  : '全部房间'}
              </span>
            </div>
            <div className="ai-perm-rooms" role="group" aria-label="成员可控房间范围">
              {rooms.map((room) => {
                const checked = draft.allowedRoomIds.includes(room.id);
                return (
                  <label className="ai-perm-room-item" key={room.id}>
                    <input
                      type="checkbox"
                      disabled={!canManage || busy}
                      checked={checked}
                      onChange={() => toggleRoom(room.id)}
                    />
                    <span>{room.name}</span>
                  </label>
                );
              })}
              {!rooms.length && <span className="muted">暂无房间</span>}
            </div>
          </div>

          <div className="settings-actions">
            {canManage && (
              <button type="submit" disabled={busy}>
                {busy ? '保存中…' : '保存权限策略'}
              </button>
            )}
            <button type="button" className="btn-text muted" disabled={busy} onClick={load}>
              刷新
            </button>
            {note && (
              <span role="status" className="ok-text ai-config-msg">
                {note}
              </span>
            )}
            {error && (
              <span role="alert" className="error ai-config-msg">
                {error}
              </span>
            )}
          </div>
        </form>
      )}

      {state && (
        <div className="ai-perm-section" data-testid="ai-permission-audit">
          <div className="sub-head">
            <div className="block-title">
              <h4>近期越权拦截记录</h4>
              <span className="muted">{state.auditLogs.length} 条</span>
            </div>
            {canManage && !!state.auditLogs.length && (
              <button
                type="button"
                className="btn-text danger"
                disabled={busy}
                onClick={clearAudit}
              >
                清空记录
              </button>
            )}
          </div>
          {!state.auditLogs.length ? (
            <p className="muted">暂无越权拦截记录</p>
          ) : (
            <div className="nl-list">
              {state.auditLogs.slice(0, 15).map((item) => (
                <div className="nl-row ai-audit-row" key={item.id}>
                  <div className="ai-audit-main">
                    <span className="ai-audit-head">
                      <strong className="nl-tone-danger">{item.operation}</strong>
                      <span className="muted">
                        {item.username}（{item.role === 'admin' ? '管理员' : '成员'}）
                      </span>
                    </span>
                    <span className="muted ai-audit-reason">
                      {item.reason}
                      {item.textPreview ? ` · 「${item.textPreview}」` : ''}
                    </span>
                  </div>
                  <span className="nl-row-delay">{formatTime(item.timestamp)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
