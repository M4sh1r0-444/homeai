import { useState } from 'react';
import { useAuth } from '../stores/authStore';

export function Login() {
  const login = useAuth(s => s.login);
  const message = useAuth(s => s.message);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault(); setError(''); setBusy(true);
    const data = new FormData(event.currentTarget);
    try { await login(data.get('username'), data.get('password')); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return <main className="login"><section className="intro"><div className="brand">⌂ HOMEAI</div><p className="eyebrow">单个家庭的智能家居系统</p><h1>从一个安心的家开始。</h1><p>管理空间、连接设备、安排日常。当前版本已建立安全的登录入口。</p><div className="stage">01 / 系统骨架与身份认证</div></section><section className="login-card"><p className="eyebrow">欢迎回来</p><h2>登录家居控制台</h2><p className="muted" aria-live="polite">{message || "使用本地初始化的管理员或成员账号。"}</p><form onSubmit={submit}><label htmlFor="username">账号</label><input id="username" name="username" autoComplete="username" required maxLength={100}/><label htmlFor="password">密码</label><input id="password" name="password" type="password" autoComplete="current-password" required maxLength={256}/>{error && <p role="alert" className="error">{error}</p>}<button disabled={busy}>{busy ? '正在登录…' : '登录'}</button></form><p className="hint">会话固定 8 小时有效，退出后立即失效。</p></section></main>;
}
