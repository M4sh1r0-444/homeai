import { create } from 'zustand';
import { spacesApi } from '../api/spaces';
import { spaceDocument, newObject, snap } from '../floorplan/adapter';
import { useDevices } from './deviceStore';
import { useAuth } from './authStore';
let timer;
export const useSpace = create((set, get) => ({
  document: null, base: null, templates: [], selected: null, dirty: false, loading: false,
  saving: false, status: '未读取', error: '', conflict: false, past: [], future: [], retired: [], notice: '', notFound: false,
  load: async (discard = false) => {
    if (get().dirty && !discard) return;
    set({loading: true, error: ''});
    try {
      const [document, templates] = await Promise.all([spacesApi.load(), spacesApi.templates()]);
      if (get().dirty && !discard) { set({loading: false}); return; }
      set({document: spaceDocument(document), base: document, templates, dirty: false, loading: false,
        status: '已保存', conflict: false, error: '', past: [], future: [], notFound: false});
    } catch (error) { set({loading: false, error: error.message, status: '读取失败', notFound: error.status===404}); }
  },
  initialize: async (widthCm,heightCm) => {
    try{await spacesApi.initialize({schemaVersion:1,widthCm,heightCm,rooms:[],walls:[],objects:[]});await get().load(true);await useDevices.getState().load();}
    catch(error){set({error:error.message});}
  },
  select: (group, id) => {
    set({selected: {group, id}});
    const item = useDevices.getState().furniture.find(obj => obj.id === id);
    if (group === 'objects' && item?.deviceId) useDevices.getState().select(item.deviceId);
  },
  edit: change => {
    if (!get().document) return;
    const document = structuredClone(get().document); change(document);
    set({past: [...get().past, get().document].slice(-100), future: [], document, dirty: true,
      status: get().conflict ? '版本冲突 · 草稿已保留' : '未保存', error: get().conflict ? get().error : ''});
    get().schedule();
  },
  schedule: () => { clearTimeout(timer); if (!get().conflict) timer = setTimeout(() => get().save(), 800); },
  save: async () => {
    clearTimeout(timer);
    if (!get().dirty || get().saving || !get().base || get().conflict || useAuth.getState().user?.role !== 'admin') return;
    const sent = get().document;
    set({saving: true, status: '保存中', error: ''});
    try {
      const result = await spacesApi.save(get().base.version, sent);
      const retired = [...new Set([...get().retired, ...get().base.objects.filter(obj => !result.document.objects.some(item => item.id === obj.id)).map(obj => obj.id)])];
      const dirty = get().document !== sent;
      set({base: result.document, document: dirty ? get().document : spaceDocument(result.document), dirty,
        saving: false, status: dirty ? '未保存' : '已保存', retired});
      await useDevices.getState().load();
      const selected = get().selected;
      const deviceId = selected?.group === 'objects' && result.furniture.find(item => item.id === selected.id)?.deviceId;
      if (deviceId) useDevices.getState().select(deviceId);
      if (dirty) get().schedule();
    } catch (error) { set({saving: false, status: error.status === 409 ? '版本冲突 · 草稿已保留' : '保存失败 · 草稿已保留', conflict: error.status === 409, error: error.message}); }
  },
  add: (template, x, y) => {
    const object = newObject(template, x ?? get().document.widthCm / 2, y ?? get().document.heightCm / 2);
    get().edit(doc => doc.objects.push(object)); get().select('objects', object.id);
  },
  addRoom: () => {
    const doc = get().document, room = {id: crypto.randomUUID(), name: '新房间', xCm: doc.widthCm / 2, yCm: doc.heightCm / 2, widthCm: Math.min(200, doc.widthCm), depthCm: Math.min(160, doc.heightCm)};
    get().edit(doc => doc.rooms.push(room)); get().select('rooms', room.id);
  },
  update: (group, id, patch) => get().edit(doc => { doc[group] = doc[group].map(item => item.id === id ? {...item, ...patch} : item); }),
  move: (group, id, x, y) => get().update(group, id, {xCm: snap(x), yCm: snap(y)}),
  remove: () => {
    const selected = get().selected; if (!selected) return;
    get().edit(doc => { doc[selected.group] = doc[selected.group].filter(item => item.id !== selected.id); }); set({selected: null});
  },
  history: direction => {
    if (get().saving) return;
    const from = direction === 'undo' ? 'past' : 'future', to = direction === 'undo' ? 'future' : 'past';
    if (!get()[from].length) return;
    const document = structuredClone(get()[from].at(-1));
    let restored = false;
    document.objects = document.objects.map(item => {
      if (!get().retired.includes(item.id)) return item;
      restored = true; return {...item, id: crypto.randomUUID()};
    });
    set({[from]: get()[from].slice(0,-1), [to]: [...get()[to], get().document], document, dirty: true,
      selected: null, status: '未保存', notice: restored ? '已保存的删除已撤销：恢复为新实例、新设备，旧设备历史保留。' : ''});
    get().schedule();
  },
  moveToRoom: (id, roomId) => {
    const room = get().document.rooms.find(room => room.id === roomId);
    if (room) get().update('objects', id, {xCm: room.xCm, yCm: room.yCm});
  },
  remote: async version => {
    if (!get().base || version <= get().base.version || get().saving) return;
    if (get().dirty) { set({notice: '服务器已有新版本。本地草稿保留；保存时将检查版本。'}); return; }
    await get().load();
  },
}));
