import { create } from 'zustand';
import { devicesApi } from '../api/devices';
import { expireSession } from '../api/client';
import { stateSocket } from '../api/stateSocket';

const terminal = new Set(['success', 'failed', 'timeout', 'cancelled', 'skipped']);
let generation = 0, socket = null, reconnectTimer = null, handshakeTimer = null, pollTimer = null, commandTimer = null;
let failures = 0, loadingSnapshot = false, pollingCommands = false;
const keyFor = (deviceId, capability) => `${deviceId}/${capability}`;
const empty = {devices: {}, commands: {}, pending: {}, notices: [], types: {}, furniture: [], document: null, selectedId: null, connection: 'stopped', controlAvailable: false, error: '', loading: true, onSpaceVersion: null};

export const useDevices = create((set, get) => ({
  ...empty,
  select: (id) => { const url = new URL(location.href); url.searchParams.set('device',id); history.replaceState(null,'',url); set({selectedId: id}); },
  ingestDevice: (device) => {
    if (!device || !Number.isSafeInteger(device.stateVersion) || device.stateVersion < 1) return;
    const old = get().devices[device.id];
    if (old && device.stateVersion <= old.stateVersion) return;
    set({devices: {...get().devices, [device.id]: device}});
  },
  ingestSnapshot: (snapshot) => {
    if (!Array.isArray(snapshot?.devices)) return;
    const before = get().devices, devices = Object.fromEntries(Object.entries(before).filter(([,device]) => device.archived));
    for (const item of snapshot.devices) {
      if (!Number.isSafeInteger(item.stateVersion)) continue;
      devices[item.id] = before[item.id]?.stateVersion > item.stateVersion ? before[item.id] : item;
    }
    const requested = new URL(location.href).searchParams.get('device');
    set({devices, controlAvailable: true, selectedId: devices[get().selectedId] ? get().selectedId : devices[requested] ? requested : Object.keys(devices)[0] || null});
  },
  ingestCommand: (command) => {
    if (!command || !Number.isSafeInteger(command.version)) return;
    const old = get().commands[command.requestId];
    if (old && old.version >= command.version) return;
    const pending = {...get().pending}, key = keyFor(command.deviceId, command.capability);
    if (pending[key]?.requestId === command.requestId && terminal.has(command.status)) delete pending[key];
    const notices = get().notices.filter(item => item.requestId !== command.requestId);
    set({commands: {...get().commands, [command.requestId]: command}, pending,
      notices: [{requestId: command.requestId, status: command.status, errorCode: command.errorCode, capability: command.capability}, ...notices].slice(0, 12)});
  },
  load: async () => {
    const current = generation;
    set({loading: true, error: ''});
    try {
      const [document, furniture, types, snapshot, active] = await Promise.all([devicesApi.floorplan(), devicesApi.furniture(), devicesApi.types(), devicesApi.state(), devicesApi.active()]);
      if (current !== generation) return;
      set({document, furniture: furniture.items, types: Object.fromEntries(types.items.map(type => [type.id, type])), loading: false});
      get().ingestSnapshot(snapshot);
      for (const command of active) {
        get().ingestCommand(command);
        if (!terminal.has(get().commands[command.requestId]?.status)) {
          const key = keyFor(command.deviceId, command.capability);
          const known = get().pending[key];
          if (!known || known.startedAt <= Date.parse(command.createdAt)) {
            const startedAt = Date.parse(command.createdAt);
            set({pending: {...get().pending, [key]: {requestId: command.requestId, deviceId: command.deviceId,
              capability: command.capability, value: command.value, startedAt, waiting: Date.now() - startedAt < 8000}}});
          }
        }
      }
    } catch (error) { if (current === generation) set({loading: false, error: error.message}); }
  },
  submit: async (deviceId, capability, value) => {
    const current = generation, key = keyFor(deviceId, capability);
    if (get().pending[key]) return;
    const requestId = crypto.randomUUID();
    set({pending: {...get().pending, [key]: {requestId, deviceId, capability, value, startedAt: Date.now(), waiting: true}}});
    try {
      const command = await devicesApi.send(deviceId, {requestId, capability, value});
      if (current === generation) get().ingestCommand(command);
    } catch (error) {
      if (current !== generation) return;
      if (error.uncertain) set({error: `请求结果待核对：${requestId}`});
      else {
        const pending = {...get().pending}; delete pending[key];
        set({pending, notices: [{requestId, status: 'rejected', capability, errorCode: error.code, message: error.message}, ...get().notices].slice(0, 12)});
      }
    }
  },
  queryPending: async () => {
    if (pollingCommands) return;
    const current = generation;
    pollingCommands = true;
    try {
      await Promise.all(Object.values(get().pending).map(async (item) => {
        try {
          const command = await devicesApi.command(item.requestId);
          if (current === generation) get().ingestCommand(command);
        } catch { /* Uncertain transport never means device success or command timeout. */ }
      }));
      if (current !== generation) return;
      const pending = {...get().pending};
      for (const [key, item] of Object.entries(pending)) {
        if (Date.now() - item.startedAt >= 8000) pending[key] = {...item, waiting: false};
      }
      set({pending});
    } finally { if (current === generation) pollingCommands = false; }
  },
  markWaitDeadline: () => {
    const pending = {...get().pending};
    let changed = false;
    for (const [key, item] of Object.entries(pending)) {
      if (item.waiting && Date.now() - item.startedAt >= 8000) {
        pending[key] = {...item, waiting: false}; changed = true;
      }
    }
    if (changed) set({pending});
  },
  start: () => {
    get().stop();
    const current = generation;
    set({...empty, connection: 'connecting'});
    const poll = async () => {
      if (loadingSnapshot) return;
      loadingSnapshot = true;
      try {
        const snapshot = await devicesApi.state();
        if (current === generation) { get().ingestSnapshot(snapshot); set({error: ''}); }
      } catch (error) { if (current === generation) set({error: error.message, controlAvailable: false}); }
      finally { if (current === generation) loadingSnapshot = false; }
    };
    const connectionFailed = (event = {}) => {
      if (current !== generation) return;
      clearTimeout(handshakeTimer);
      set({controlAvailable: false});
      if (event.code === 4401) { get().stop(); expireSession(); return; }
      failures += 1;
      if (failures >= 2) {
        set({connection: 'polling'});
        if (!pollTimer) { poll(); pollTimer = setInterval(poll, 2000); }
      } else set({connection: 'reconnecting'});
      const delays = [1, 2, 4, 8, 16, 30];
      const delay = delays[Math.min(failures - 1, delays.length - 1)] * (0.8 + Math.random() * 0.4);
      reconnectTimer = setTimeout(connect, delay * 1000);
    };
    const connect = () => {
      if (current !== generation) return;
      let connection;
      try { connection = stateSocket(); }
      catch { connectionFailed(); return; }
      socket = connection;
      handshakeTimer = setTimeout(() => connection.close(), 5000);
      connection.onmessage = (message) => {
        if (current !== generation) return;
        let event;
        try { event = JSON.parse(message.data); } catch { return; }
        if (event.schemaVersion !== 1) { connection.close(); return; }
        if (event.type === 'state.snapshot') {
          clearTimeout(handshakeTimer);
          get().ingestSnapshot(event.data); failures = 0;
          clearInterval(pollTimer); pollTimer = null; set({connection: 'live', error: ''});
          get().queryPending();
        } else if (event.type === 'device.updated') get().ingestDevice(event.data);
        else if (event.type === 'command.updated') get().ingestCommand(event.data);
        else if (event.type === 'resync.required') connection.close();
        else if (event.type === 'catalog.updated') { poll(); get().load(); }
        else if (event.type === 'floorplan.updated') { poll(); get().load(); get().onSpaceVersion?.(event.data.version); }
      };
      connection.onclose = connectionFailed;
      connection.onerror = () => { connection.close(); };
    };
    connect(); get().load();
    commandTimer = setInterval(() => { get().markWaitDeadline(); get().queryPending(); }, 500);
  },
  stop: () => {
    generation += 1;
    clearTimeout(reconnectTimer); clearTimeout(handshakeTimer); clearInterval(pollTimer); clearInterval(commandTimer);
    if (socket) { socket.onclose = null; socket.close(); socket = null; }
    reconnectTimer = pollTimer = commandTimer = null;
    failures = 0; loadingSnapshot = pollingCommands = false;
    set({...empty, loading: false});
  },
}));
