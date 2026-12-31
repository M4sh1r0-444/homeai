import { create } from 'zustand';
import { api, sessionTransport } from '../api/client';

export const useAuth = create((set, get) => ({
  user: null, expiresAt: null, loading: true, message: '',
  clear: () => { sessionTransport(null, get().clear); set({user: null, csrfToken: null, expiresAt: null, loading: false, message: '请重新登录'}); history.replaceState(null, '', '/login'); },
  accept: (session, restore = false) => { sessionTransport(session.csrfToken, get().clear); if (!restore || !['/home','/types','/items','/devices','/environment','/scenes','/settings','/assistant'].includes(location.pathname)) history.replaceState(null, '', '/home'); set({...session, loading: false, message: ''}); },
  restore: async () => { try { get().accept(await api('/auth/me'), true); } catch (error) { get().clear(); set({message: error.message}); } },
  login: async (username, password) => { get().accept(await api('/auth/login', {method: 'POST', body: {username, password}})); },
  logout: async () => { await api('/auth/logout', {method: 'POST'}); get().clear(); },
}));
