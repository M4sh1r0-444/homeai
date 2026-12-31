import { create } from 'zustand';
import { assistant } from '../api/assistant';
import { useAuth } from './authStore';
import { useDevices } from './deviceStore';
import { useSpace } from './spaceStore';

const STORAGE_PREFIX = 'homeai:assistant:v1:';
const MAX_TURNS = 30;
let sessionGen = 0;

function storageKey(ownerId) {
  return ownerId ? `${STORAGE_PREFIX}${ownerId}` : null;
}

export function isTurnWaiting(turn) {
  return Boolean(
    turn &&
      turn.preview &&
      !turn.job &&
      !turn.outcome &&
      !turn.notice &&
      !turn.retry &&
      ['needs_clarification', 'needs_confirmation'].includes(turn.preview.status),
  );
}

function expireTurns(turns) {
  const now = Date.now();
  let changed = false;
  const next = turns.map((t) => {
    if (isTurnWaiting(t) && t.preview?.expiresAt && Date.parse(t.preview.expiresAt) <= now) {
      changed = true;
      return { ...t, notice: '预览已过期，请重新发送指令。' };
    }
    return t;
  });
  return changed ? next : turns;
}

function readStorage(ownerId) {
  const key = storageKey(ownerId);
  if (!key) return null;
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return null;
    const data = JSON.parse(raw);
    const rawTurns = Array.isArray(data?.turns) ? data.turns.slice(-MAX_TURNS) : [];
    const turns = expireTurns(
      rawTurns.map((t) =>
        t?.pending
          ? { ...t, pending: false, error: t.error || '页面刷新导致请求中断，请重新发送。' }
          : t,
      ),
    );
    return {
      turns,
      mode: data?.mode === 'keyword' ? 'keyword' : 'auto',
      text: typeof data?.text === 'string' ? data.text : '',
    };
  } catch {
    return null;
  }
}

function writeStorage(ownerId, { turns, mode, text }) {
  const key = storageKey(ownerId);
  if (!key) return;
  try {
    if (!turns.length && !text && mode === 'auto') {
      sessionStorage.removeItem(key);
      return;
    }
    const trimmed = turns.slice(-MAX_TURNS);
    sessionStorage.setItem(key, JSON.stringify({ turns: trimmed, mode, text }));
  } catch {
    try {
      const compact = turns.slice(-MAX_TURNS).map(({ baseDoc, ...rest }) => {
        void baseDoc;
        return rest;
      });
      sessionStorage.setItem(key, JSON.stringify({ turns: compact, mode, text }));
    } catch {
      // Ignore storage quota or private mode restrictions; in-memory state still works.
    }
  }
}

function removeStorage(ownerId) {
  const key = storageKey(ownerId);
  if (!key) return;
  try {
    sessionStorage.removeItem(key);
  } catch {
    // Ignore storage access errors.
  }
}

function recentHistory(list) {
  const items = [];
  for (const t of list.filter((x) => x.preview)) {
    items.push({ role: 'user', text: t.userText.slice(0, 500) });
    const reply = (
      t.outcome?.summary ||
      t.preview.reply ||
      t.preview.summary ||
      t.preview.reason ||
      ''
    ).slice(0, 500);
    if (reply) items.push({ role: 'assistant', text: reply });
  }
  return items.slice(-6);
}

const empty = {
  ownerId: null,
  aiConfig: null,
  aiPermissions: null,
  text: '',
  mode: 'auto',
  turns: [],
  busy: false,
};

export const useAssistant = create((set, get) => {
  const persist = () => {
    const { ownerId, turns, mode, text } = get();
    writeStorage(ownerId, { turns, mode, text });
  };

  const patchTurn = (id, patch) => {
    set((state) => ({
      turns: state.turns.map((t) => (t.id === id ? { ...t, ...patch } : t)),
    }));
    persist();
  };

  const executeTurn = async (
    turnId,
    preview,
    body = {
      requestId: crypto.randomUUID(),
      parseId: preview.parseId,
      confirmationId: preview.confirmationId,
    },
    gen = sessionGen,
  ) => {
    try {
      const res = await assistant.executePlan(body);
      if (gen !== sessionGen) return;
      const patch = { retry: null, error: '' };
      if (res.commandRequestIds?.length || res.sceneExecution) {
        patch.job = { id: res.executionId, actions: preview.actions, result: null };
      }
      if (
        res.floorplanVersion ||
        res.createdScenes?.length ||
        res.updatedScenes?.length ||
        res.deletedSceneNames?.length ||
        res.movedFurnitureCount ||
        res.updatedWallCount
      ) {
        patch.outcome = res;
      }
      patchTurn(turnId, patch);
      if (res.floorplanVersion) {
        await Promise.all([useSpace.getState().load(true), useDevices.getState().load()]);
      }
    } catch (e) {
      if (gen !== sessionGen) return;
      if (e.uncertain || e.status >= 500) {
        patchTurn(turnId, { retry: body, error: e.message });
      } else {
        patchTurn(turnId, { retry: null, notice: '未受理，请重新解析。', error: e.message });
      }
    }
  };

  return {
    ...empty,

    syncOwner: (userId) => {
      const nextOwner = userId || null;
      if (nextOwner === get().ownerId) {
        get().syncExpired();
        return;
      }
      sessionGen += 1;
      const restored = readStorage(nextOwner);
      set({
        ...empty,
        ownerId: nextOwner,
        ...(restored || {}),
      });
    },

    reset: (clearStorage = true) => {
      const prevOwner = get().ownerId;
      sessionGen += 1;
      if (clearStorage) removeStorage(prevOwner);
      set({ ...empty });
    },

    refreshConfig: async () => {
      const gen = sessionGen;
      try {
        const state = await assistant.getConfig();
        if (gen === sessionGen) set({ aiConfig: state });
      } catch {
        // Keep existing cached status if config endpoint fails transiently.
      }
    },

    setAiConfig: (aiConfig) => set({ aiConfig }),

    refreshPermissions: async () => {
      const gen = sessionGen;
      try {
        const state = await assistant.getPermissions();
        if (gen === sessionGen) set({ aiPermissions: state });
      } catch {
        // Keep cached permissions state on transient fetch error.
      }
    },

    setAiPermissions: (aiPermissions) => set({ aiPermissions }),

    setText: (text) => {
      set({ text });
      persist();
    },

    setMode: (mode) => {
      set({ mode });
      persist();
    },

    clearTurns: () => {
      if (get().busy) return;
      set({ turns: [] });
      persist();
    },

    syncExpired: () => {
      const cur = get().turns;
      const next = expireTurns(cur);
      if (next !== cur) {
        set({ turns: next });
        persist();
      }
    },

    setJobResult: (turnId, result) => {
      let changed = false;
      set((state) => ({
        turns: state.turns.map((t) => {
          if (t.id !== turnId || !t.job) return t;
          changed = true;
          return { ...t, job: { ...t.job, result } };
        }),
      }));
      if (changed) persist();
    },

    submitPrompt: async (overrideText) => {
      const state = get();
      const latest = state.turns[state.turns.length - 1] || null;
      const locked = state.busy || isTurnWaiting(latest) || Boolean(latest?.retry);
      const prompt = (overrideText ?? state.text).trim();
      if (!prompt || locked) return;

      const gen = sessionGen;
      const turnId = crypto.randomUUID();
      const history = recentHistory(state.turns);
      const mode = state.mode;
      set({
        busy: true,
        text: '',
        turns: [
          ...state.turns.slice(-(MAX_TURNS - 1)),
          {
            id: turnId,
            userText: prompt,
            mode,
            createdAt: new Date().toISOString(),
            pending: true,
            preview: null,
            baseDoc: null,
            job: null,
            outcome: null,
            notice: '',
            retry: null,
            error: '',
          },
        ],
      });
      persist();

      try {
        const p = await assistant.plan(prompt, mode, undefined, history);
        if (gen !== sessionGen) return;
        const baseDoc = p.spaceChange ? useSpace.getState().document : null;
        patchTurn(turnId, { pending: false, preview: p, baseDoc });
        if (p.status === 'ready') {
          await executeTurn(turnId, p, undefined, gen);
        }
      } catch (e) {
        if (gen === sessionGen) {
          patchTurn(turnId, { pending: false, error: e.message });
        }
      } finally {
        if (gen === sessionGen) set({ busy: false });
      }
    },

    clarifyTurn: async (turn, deviceId) => {
      if (get().busy) return;
      const gen = sessionGen;
      set({ busy: true });
      patchTurn(turn.id, { error: '', pending: true });
      try {
        const p = await assistant.plan(turn.userText, turn.mode || get().mode, {
          parseId: turn.preview.parseId,
          deviceIds: [deviceId],
        });
        if (gen !== sessionGen) return;
        const baseDoc = p.spaceChange ? useSpace.getState().document : null;
        patchTurn(turn.id, { pending: false, preview: p, baseDoc, notice: '' });
        if (p.status === 'ready') {
          await executeTurn(turn.id, p, undefined, gen);
        }
      } catch (e) {
        if (gen === sessionGen) patchTurn(turn.id, { pending: false, error: e.message });
      } finally {
        if (gen === sessionGen) set({ busy: false });
      }
    },

    confirmTurn: async (turn) => {
      if (get().busy) return;
      const gen = sessionGen;
      set({ busy: true });
      patchTurn(turn.id, { error: '' });
      try {
        await executeTurn(turn.id, turn.preview, turn.retry || undefined, gen);
      } finally {
        if (gen === sessionGen) set({ busy: false });
      }
    },

    cancelTurn: async (turn) => {
      if (get().busy) return;
      const gen = sessionGen;
      set({ busy: true });
      patchTurn(turn.id, { error: '' });
      try {
        await assistant.cancelPlan(turn.preview.parseId);
        if (gen === sessionGen) patchTurn(turn.id, { notice: '已取消，未下发命令。', retry: null });
      } catch (e) {
        if (gen === sessionGen) patchTurn(turn.id, { error: e.message });
      } finally {
        if (gen === sessionGen) set({ busy: false });
      }
    },
  };
});

useAuth.subscribe((state, prev) => {
  const nextId = state.user?.id || null;
  const prevId = prev.user?.id || null;
  if (!nextId && prevId) {
    useAssistant.getState().reset(true);
  } else if (nextId && nextId !== prevId) {
    useAssistant.getState().syncOwner(nextId);
  }
});
