import { useEffect, useState } from 'react';
import { catalogApi } from '../api/catalog';
import { MetadataFields } from '../components/MetadataFields';
import { useAuth } from '../stores/authStore';
import { useSpace } from '../stores/spaceStore';

const IMAGES = [
  'generic',
  'sofa',
  'bed',
  'light',
  'ac',
  'curtain',
  'temperature',
  'humidity',
  'illuminance',
  'presence',
];

const deviceDraft = () => ({ code: '', name: '', iconKey: 'generic', capabilities: [] });
const templateDraft = () => ({
  code: '',
  name: '',
  iconKey: 'generic',
  category: 'furniture',
  defaultWidthCm: 40,
  defaultDepthCm: 40,
  defaultHeightCm: 40,
  imagePath: '/assets/generic.svg',
  attributeDefinitions: [],
  deviceTypeId: null,
});

export function TypeManager() {
  const admin = useAuth((state) => state.user.role === 'admin');
  const [resource, setResource] = useState('device-types');
  const [draft, setDraft] = useState(deviceDraft);
  const [types, setTypes] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [categories, setCategories] = useState([]);
  const [category, setCategory] = useState({ code: '', name: '' });
  const [showCategory, setShowCategory] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const [d, f, c] = await Promise.all([
        catalogApi.types(),
        catalogApi.templates(),
        catalogApi.categories(),
      ]);
      setTypes(d);
      setTemplates(f);
      setCategories(c);
      setError('');
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const patch = (value) => setDraft({ ...draft, ...value });
  const isDevice = resource === 'device-types';

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const value = await catalogApi.save(resource, draft);
      setDraft(value);
      setMessage('类型已保存');
      await load();
      useSpace.setState({ templates: await catalogApi.templates() });
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  }

  async function submitCategory(event) {
    event.preventDefault();
    try {
      await catalogApi.category(category);
      setCategory({ code: '', name: '' });
      await load();
      setMessage('类别已创建');
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <section className="surface">
      <h2 className="sr-only">类型与能力</h2>
      <div className="block-head" style={{ alignItems: 'center' }}>
        <div className="tabs-open" style={{ margin: 0 }}>
          <button
            type="button"
            className={`btn-text ${isDevice ? 'active' : ''}`}
            onClick={() => {
              setResource('device-types');
              setDraft(deviceDraft());
            }}
          >
            设备类型
          </button>
          <button
            type="button"
            className={`btn-text ${!isDevice ? 'active' : ''}`}
            onClick={() => {
              setResource('furniture-types');
              setDraft(templateDraft());
            }}
          >
            家具模板
          </button>
        </div>
        <div className="types-head-actions">
          <button
            type="button"
            className="btn-text accent"
            onClick={() => setDraft(isDevice ? deviceDraft() : templateDraft())}
          >
            新建类型
          </button>
          {admin && (
            <button
              type="button"
              className="btn-text muted"
              aria-expanded={showCategory}
              onClick={() => setShowCategory((v) => !v)}
            >
              {showCategory ? '收起注册类别' : '注册类别'}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="inline-alert" role="alert">
          <span>{error}</span>
          <button type="button" className="btn-text accent" onClick={load}>
            重试读取类型
          </button>
        </div>
      )}

      {message && (
        <p className="muted editor-notice" role="status">
          {message}
        </p>
      )}

      {loading && <p className="muted">正在读取类型…</p>}

      <div className="type-layout">
        <div className="table-scroll">
          <table className="table-hairline">
            <thead>
              <tr>
                <th>名称 / 编码</th>
                <th>状态</th>
                <th style={{ textAlign: 'right' }}>操作</th>
              </tr>
            </thead>
            <tbody>
              {(isDevice ? types : templates).map((type) => (
                <tr key={type.id} data-selected={Boolean(draft.id && draft.id === type.id)}>
                  <td>
                    <div className="item-cell">
                      {!isDevice && <img className="type-image" src={type.imagePath} alt={type.name} />}
                      <div className="item-name-col">
                        <strong>{type.name}</strong>
                        <code>{type.code}</code>
                      </div>
                    </div>
                  </td>
                  <td>
                    <span className="status-dot">
                      <span className={`dot ${type.archived ? 'muted' : ''}`} />
                      {type.archived ? '已归档' : '可布放'}
                    </span>
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-text accent"
                        onClick={() => setDraft(structuredClone(type))}
                      >
                        {admin ? '编辑' : '查看'}
                      </button>
                      {admin && !type.archived && (
                        <button
                          type="button"
                          className="btn-text danger"
                          onClick={async () => {
                            if (!window.confirm('归档后禁止新增实例，保留已有实例和历史。确认？')) return;
                            try {
                              await catalogApi.archive(resource, type);
                              await load();
                              setMessage('已归档，现有实例保留');
                            } catch (e) {
                              setError(e.message);
                            }
                          }}
                        >
                          归档
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <form className="type-form" onSubmit={save}>
          <fieldset disabled={!admin || saving || draft.archived}>
            <legend className="type-form-legend">{isDevice ? '设备类型定义' : '家具模板定义'}</legend>

            <div className="type-form-grid">
              <label>
                类型编码
                <input
                  aria-label="类型编码"
                  required
                  pattern="[a-z][a-z0-9_]{1,63}"
                  readOnly={!!draft.id}
                  value={draft.code}
                  onChange={(e) => patch({ code: e.target.value })}
                />
              </label>

              <label>
                类型名称
                <input
                  aria-label="类型名称"
                  required
                  maxLength={100}
                  value={draft.name}
                  onChange={(e) => patch({ name: e.target.value })}
                />
              </label>

              <label>
                图标标识
                <input value={draft.iconKey} onChange={(e) => patch({ iconKey: e.target.value })} />
              </label>

              {!isDevice && (
                <>
                  <label>
                    类别
                    <select
                      aria-label="模板类别"
                      value={draft.category}
                      onChange={(e) => patch({ category: e.target.value })}
                    >
                      {categories.map((c) => (
                        <option key={c.code} value={c.code}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="prop-full">
                    关联设备类型
                    <select
                      aria-label="关联设备类型"
                      value={draft.deviceTypeId || ''}
                      onChange={(e) => patch({ deviceTypeId: e.target.value || null })}
                    >
                      <option value="">普通家具</option>
                      {types.map((t) => (
                        <option key={t.id} value={t.id} disabled={t.archived}>
                          {t.name}
                          {t.archived ? '（已归档）' : ''}
                        </option>
                      ))}
                    </select>
                  </label>

                  <div className="type-dim-row">
                    {['defaultWidthCm', 'defaultDepthCm', 'defaultHeightCm'].map((key, i) => (
                      <label key={key}>
                        {['默认宽度', '默认深度', '默认高度'][i]} (cm)
                        <input
                          aria-label={key}
                          type="number"
                          required
                          min="0.1"
                          max="10000"
                          step="any"
                          value={draft[key]}
                          onChange={(e) => patch({ [key]: Number(e.target.value) })}
                        />
                      </label>
                    ))}
                  </div>

                  <div className="type-image-row">
                    <label>
                      本地示意图
                      <select
                        aria-label="本地示意图"
                        value={draft.imagePath}
                        onChange={(e) => patch({ imagePath: e.target.value })}
                      >
                        {IMAGES.map((n) => (
                          <option key={n} value={`/assets/${n}.svg`}>
                            {n}
                          </option>
                        ))}
                      </select>
                    </label>
                    <img className="type-preview" src={draft.imagePath} alt="模板示意图预览" />
                  </div>
                </>
              )}
            </div>

            <MetadataFields
              value={isDevice ? draft.capabilities : draft.attributeDefinitions}
              onChange={(value) => patch(isDevice ? { capabilities: value } : { attributeDefinitions: value })}
            />

            <div className="type-form-submit">
              <button type="submit" disabled={saving}>
                保存类型
              </button>
            </div>
          </fieldset>
        </form>
      </div>

      {admin && showCategory && (
        <>
          <div className="module-divider" />
          <form className="category-form" onSubmit={submitCategory}>
            <h3>注册类别</h3>
            <div className="category-fields">
              <label>
                类别编码
                <input
                  aria-label="类别编码"
                  required
                  value={category.code}
                  onChange={(e) => setCategory({ ...category, code: e.target.value })}
                />
              </label>
              <label>
                类别名称
                <input
                  aria-label="类别名称"
                  required
                  value={category.name}
                  onChange={(e) => setCategory({ ...category, name: e.target.value })}
                />
              </label>
              <button type="submit">创建类别</button>
            </div>
          </form>
        </>
      )}
    </section>
  );
}
