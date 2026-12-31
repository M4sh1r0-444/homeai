import { useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { useAuth } from './stores/authStore';
import { Login } from './pages/Login';
import { Home } from './pages/Home';
import './style.css';
import './editor.css';
import './control.css';
import './faults.css';
import './automation.css';

function App() {
  const { user, loading, restore, expiresAt, clear } = useAuth();
  useEffect(() => {
    restore();
  }, [restore]);
  useEffect(() => {
    if (!expiresAt) return;
    const timer = setTimeout(clear, Math.max(0, new Date(expiresAt).getTime() - Date.now()));
    return () => clearTimeout(timer);
  }, [expiresAt, clear]);
  if (loading) return <main className="loading">正在检查会话…</main>;
  return user ? <Home /> : <Login />;
}
createRoot(document.getElementById('root')).render(<App />);
