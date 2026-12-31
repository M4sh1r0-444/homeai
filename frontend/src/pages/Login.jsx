import { useState } from 'react';
import { useAuth } from '../stores/authStore';
import { InfoTip } from '../components/InfoTip';

export function Login() {
  const login = useAuth((s) => s.login);
  const message = useAuth((s) => s.message);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    const data = new FormData(event.currentTarget);
    try {
      await login(data.get('username'), data.get('password'));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <section className="login-box">
        <div className="login-brand">⌂ HOMEAI</div>
        <h1>登录家居控制台</h1>
        {message && (
          <p className="muted" aria-live="polite" style={{ marginBottom: 18 }}>
            {message}
          </p>
        )}
        <form className="login-form" onSubmit={submit}>
          <label htmlFor="username">
            账号
            <input id="username" name="username" autoComplete="username" required maxLength={100} />
          </label>
          <label htmlFor="password">
            密码
            <input id="password" name="password" type="password" autoComplete="current-password" required maxLength={256} />
          </label>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <button className="btn-solid" disabled={busy}>
            {busy ? '正在登录…' : '登录'}
          </button>
        </form>
        <div className="login-foot">
          <InfoTip text="使用本地初始化的管理员或成员账号登录。会话固定 8 小时有效，退出后立即失效。">
            <span style={{ cursor: 'help' }}>账号与会话说明 ⓘ</span>
          </InfoTip>
        </div>
      </section>
    </main>
  );
}
