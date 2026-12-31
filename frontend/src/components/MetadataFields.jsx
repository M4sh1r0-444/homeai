const fresh = () => ({ key: '', label: '', dataType: 'boolean', writable: true, defaultValue: false });

export function MetadataFields({ value, onChange }) {
  const update = (index, patch) => onChange(value.map((cap, i) => (i === index ? { ...cap, ...patch } : cap)));

  return (
    <div className="metadata">
      <div className="meta-head">
        <span className="meta-title">能力 / 静态属性定义</span>
        <button type="button" className="btn-text accent" onClick={() => onChange([...value, fresh()])}>
          添加字段
        </button>
      </div>

      {value.map((cap, i) => (
        <div className="meta-field" key={i}>
          <div className="meta-field-head">
            <span className="meta-field-index">字段 {i + 1}</span>
            <button
              type="button"
              className="btn-text danger"
              onClick={() => onChange(value.filter((c, n) => n !== i))}
            >
              移除字段 {i + 1}
            </button>
          </div>

          <div className="meta-grid">
            <label>
              键
              <input
                required
                aria-label={`字段${i + 1}键`}
                value={cap.key}
                onChange={(e) => update(i, { key: e.target.value })}
              />
            </label>

            <label>
              标签
              <input
                required
                aria-label={`字段${i + 1}标签`}
                value={cap.label}
                onChange={(e) => update(i, { label: e.target.value })}
              />
            </label>

            <label>
              数据类型
              <select
                aria-label={`字段${i + 1}类型`}
                value={cap.dataType}
                onChange={(e) => {
                  const dataType = e.target.value;
                  const next = {
                    key: cap.key,
                    label: cap.label,
                    writable: cap.writable,
                    dataType,
                    defaultValue: dataType === 'boolean' ? false : dataType === 'number' ? 0 : 'option',
                  };
                  if (dataType === 'number') Object.assign(next, { min: 0, max: 100, step: 1, unit: '%' });
                  if (dataType === 'enum') next.options = ['option'];
                  onChange(value.map((c, n) => (n === i ? next : c)));
                }}
              >
                <option value="boolean">布尔</option>
                <option value="number">数值</option>
                <option value="enum">枚举</option>
              </select>
            </label>

            <label>
              默认值
              {cap.dataType === 'boolean' ? (
                <select
                  aria-label={`字段${i + 1}默认值`}
                  value={String(cap.defaultValue)}
                  onChange={(e) => update(i, { defaultValue: e.target.value === 'true' })}
                >
                  <option value="false">关闭 / 否</option>
                  <option value="true">开启 / 是</option>
                </select>
              ) : (
                <input
                  aria-label={`字段${i + 1}默认值`}
                  type={cap.dataType === 'number' ? 'number' : 'text'}
                  step="any"
                  value={cap.defaultValue}
                  onChange={(e) =>
                    update(i, {
                      defaultValue: cap.dataType === 'number' ? Number(e.target.value) : e.target.value,
                    })
                  }
                />
              )}
            </label>

            <label className="prop-check">
              <input
                type="checkbox"
                checked={cap.writable}
                onChange={(e) => update(i, { writable: e.target.checked })}
              />
              允许控制
            </label>

            {cap.dataType === 'number' &&
              ['min', 'max', 'step', 'unit'].map((key) => (
                <label key={key}>
                  {key}
                  <input
                    aria-label={`字段${i + 1}${key}`}
                    type={key === 'unit' ? 'text' : 'number'}
                    step="any"
                    required
                    value={cap[key]}
                    onChange={(e) =>
                      update(i, { [key]: key === 'unit' ? e.target.value : Number(e.target.value) })
                    }
                  />
                </label>
              ))}

            {cap.dataType === 'enum' && (
              <label className="meta-span-2">
                选项（逗号分隔）
                <input
                  value={cap.options.join(',')}
                  onChange={(e) => update(i, { options: e.target.value.split(',').map((s) => s.trim()) })}
                />
              </label>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
