import { useCallback, useEffect, useState } from 'react';
import { assistant } from '../api/assistant';
import { InfoTip } from './InfoTip';
import '../pages/assistant.css';

const PRESETS = [
  { id: 'deepseek', label: 'DeepSeek', url: 'https://api.deepseek.com/chat/completions', model: 'deepseek-flash' },
  { id: 'qwen', label: '通义千问', url: 'https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions', model: 'qwen-plus' },
  { id: 'zhipu', label: '智谱 GLM', url: 'https://open.bigmodel.cn/api/paas/v4/chat/completions', model: 'glm-4-flash' },
  { id: 'siliconflow', label: '硅基流动', url: 'https://api.siliconflow.cn/v1/chat/completions', model: 'Qwen/Qwen2.5-7B-Instruct' },
  { id: 'openai', label: 'OpenAI', url: 'https://api.openai.com/v1/chat/completions', model: 'gpt-4o-mini' },
];

const SOURCE_LABELS = {
  personal: '个人配置',
  global: '全局默认',
  env: '环境变量',
  none: '未配置',
};

const HELP_TEXT =
  '支持 OpenAI 兼容 HTTPS 地址（可只填 Base URL 自动补全）。生效顺序：个人配置 ＞ 管理员全局 ＞ 环境变量 ＞ 关键词降级。密钥在后端加密独立存储，不写入策略表、导出或日志，且不回显明文。';

export function AIConfigPanel({ onChanged, compact = false }) {
  const [config, setConfig] = useState(null);
  const [scope, setScope] = useState('personal');
  const [url, setUrl] = useState('');
  const [model, setModel] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [showKey, setShowKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [testResult, setTestResult] = useState(null);

  const syncForm = useCallback((state, targetScope) => {
    const slot = targetScope === 'global' ? state?.globalConfig : state?.personal;
    setUrl(slot?.url || '');
    setModel(slot?.model || '');
    setApiKey('');
  }, []);

  const load = useCallback(async () => {
    setError('');
    setBusy(true);
    try {
      const state = await assistant.getConfig();
      setConfig(state);
      const nextScope = scope === 'global' && !state.canManageGlobal ? 'personal' : scope;
      setScope(nextScope);
      syncForm(state, nextScope);
      onChanged?.(state);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }, [onChanged, scope, syncForm]);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function switchScope(nextScope) {
    setScope(nextScope);
    setError('');
    setNote('');
    setTestResult(null);
    if (config) syncForm(config, nextScope);
  }

  function applyPreset(preset) {
    setUrl(preset.url);
    setModel(preset.model);
    setError('');
    setNote('');
  }

  const activeSlot = scope === 'global' ? config?.globalConfig : config?.personal;
  const canEditCurrentScope =
    !config || (scope === 'global' ? config.canManageGlobal : config.canManagePersonal !== false);

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError('');
    setNote('');
    setTestResult(null);
    try {
      const state = await assistant.saveConfig({
        scope,
        url: url.trim(),
        model: model.trim(),
        apiKey: apiKey.trim() || null,
      });
      setConfig(state);
      syncForm(state, scope);
      onChanged?.(state);
      setNote(scope === 'global' ? '全局默认已保存' : '个人配置已保存');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function clear() {
    setBusy(true);
    setError('');
    setNote('');
    setTestResult(null);
    try {
      const state = await assistant.clearConfig(scope);
      setConfig(state);
      syncForm(state, scope);
      onChanged?.(state);
      setNote(scope === 'global' ? '全局配置已清除' : '个人配置已清除');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setTesting(true);
    setError('');
    setTestResult(null);
    try {
      const hasDraft = Boolean(url.trim() || model.trim() || apiKey.trim());
      const res = await assistant.testConfig(
        hasDraft
          ? {
              scope,
              url: url.trim() || null,
              model: model.trim() || null,
              apiKey: apiKey.trim() || null,
            }
          : { scope },
      );
      setTestResult(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className={`ai-config-panel${compact ? ' is-compact' : ''}`}>
      <div className="sub-head">
        <div className="block-title">
          <h3>模型配置</h3>
          <InfoTip text={HELP_TEXT} />
          {config && (
            <div className="tabs-open" role="tablist" aria-label="模型配置范围" style={{ margin: '0 0 0 12px' }}>
              <button
                type="button"
                role="tab"
                aria-selected={scope === 'personal'}
                className={`btn-text ${scope === 'personal' ? 'active' : ''}`}
                onClick={() => switchScope('personal')}
              >
                个人{config.personal.configured ? ' · 已配' : ''}
              </button>
              {config.canManageGlobal && (
                <button
                  type="button"
                  role="tab"
                  aria-selected={scope === 'global'}
                  className={`btn-text ${scope === 'global' ? 'active' : ''}`}
                  onClick={() => switchScope('global')}
                >
                  全局{config.globalConfig.configured ? ' · 已配' : ''}
                </button>
              )}
            </div>
          )}
        </div>
        {config && (
          <span className="status-dot" data-testid="ai-active-status">
            <span className={`dot ${config.configured ? '' : 'muted'}`} />
            {config.configured
              ? `${SOURCE_LABELS[config.activeSource]} · ${config.activeModel}`
              : '未配置'}
          </span>
        )}
      </div>

      {canEditCurrentScope ? (
        <>
          <div className="ai-presets">
            <span className="muted">预设</span>
            {PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                className="btn-text"
                disabled={busy || testing}
                onClick={() => applyPreset(p)}
              >
                {p.label}
              </button>
            ))}
          </div>

          <form onSubmit={save} className="ai-config-form">
            <div className="ai-config-grid">
              <label className="ai-config-wide">
                接口地址
                <input
                  aria-label="模型接口地址"
                  type="url"
                  required
                  disabled={busy || testing}
                  placeholder="https://api.deepseek.com"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
              </label>
              <label>
                模型 ID
                <input
                  aria-label="模型 ID"
                  type="text"
                  required
                  disabled={busy || testing}
                  placeholder="deepseek-flash"
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                />
              </label>
              <label>
                <span>
                  API Key
                  {activeSlot?.configured && activeSlot.keyMask && (
                    <code className="ai-key-mask"> {activeSlot.keyMask}</code>
                  )}
                </span>
                <div className="ai-key-input-row">
                  <input
                    aria-label="模型 API Key"
                    type={showKey ? 'text' : 'password'}
                    autoComplete="off"
                    disabled={busy || testing}
                    required={!activeSlot?.configured}
                    placeholder={activeSlot?.configured ? '留空沿用已保存密钥' : 'sk-...'}
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn-text muted"
                    disabled={busy || testing}
                    onClick={() => setShowKey((v) => !v)}
                  >
                    {showKey ? '隐藏' : '显示'}
                  </button>
                </div>
              </label>
            </div>

            <div className="settings-actions">
              <button type="submit" disabled={busy || testing}>
                {busy ? '保存中…' : '保存'}
              </button>
              <button
                type="button"
                className="btn-text accent"
                disabled={busy || testing}
                onClick={test}
              >
                {testing ? '测试中…' : '测试连接'}
              </button>
              {activeSlot?.configured && (
                <button
                  type="button"
                  className="btn-text danger"
                  disabled={busy || testing}
                  onClick={clear}
                >
                  清除
                </button>
              )}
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
        </>
      ) : (
        <div className="settings-actions">
          <span className="muted">
            管理员已关闭成员自配个人模型 Key，当前沿用全局默认或本地关键词。
          </span>
          {config?.configured && (
            <button
              type="button"
              className="btn-text accent"
              disabled={busy || testing}
              onClick={test}
            >
              {testing ? '测试中…' : '测试当前连接'}
            </button>
          )}
          {error && (
            <span role="alert" className="error ai-config-msg">
              {error}
            </span>
          )}
        </div>
      )}

      {testResult && (
        <p
          role="status"
          className={`ai-config-msg ${testResult.ok ? 'ok-text' : 'error'}`}
          data-testid="ai-test-result"
        >
          {testResult.message}
          {testResult.totalTokens != null ? ` · ${testResult.totalTokens} tokens` : ''}
        </p>
      )}
    </div>
  );
}
