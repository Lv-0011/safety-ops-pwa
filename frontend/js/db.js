// IndexedDB 轻封装：不引第三方库，保证离线可用且可审计
const DB_NAME = 'safetyops';
const DB_VERSION = 1;
const STORES = ['sops', 'jsas', 'permits', 'hazards', 'certificates', 'training', 'people', 'queue', 'meta'];

let dbPromise = null;

function openDB() {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = (e) => {
      const db = e.target.result;
      STORES.forEach((name) => {
        if (!db.objectStoreNames.contains(name)) {
          db.createObjectStore(name, { keyPath: 'key' });
        }
      });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return dbPromise;
}

function tx(store, mode = 'readonly') {
  return openDB().then((db) => db.transaction(store, mode).objectStore(store));
}

function wrap(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function all(store) {
  const os = await tx(store);
  return wrap(os.getAll());
}

export async function get(store, key) {
  const os = await tx(store);
  return wrap(os.get(key));
}

export async function put(store, item) {
  const os = await tx(store, 'readwrite');
  return wrap(os.put(item));
}

export async function putAll(store, items) {
  if (!items || !items.length) return;
  const os = await tx(store, 'readwrite');
  items.forEach((it) => os.put(it));
  return new Promise((resolve, reject) => {
    os.transaction.oncomplete = () => resolve(items.length);
    os.transaction.onerror = () => reject(os.transaction.error);
  });
}

export async function del(store, key) {
  const os = await tx(store, 'readwrite');
  return wrap(os.delete(key));
}

export async function clear(store) {
  const os = await tx(store, 'readwrite');
  return wrap(os.clear());
}

// ---- 离线操作队列：一条记录 = 一次待推送的写操作 ----
export async function queueAdd(op) {
  return put('queue', { key: op.client_uuid, ...op, queued_at: new Date().toISOString() });
}

export async function queueAll() {
  const items = await all('queue');
  return items.sort((a, b) => (a.queued_at > b.queued_at ? 1 : -1));
}

export async function queueRemove(client_uuid) {
  return del('queue', client_uuid);
}

export async function metaGet(key, fallback = null) {
  const row = await get('meta', key);
  return row ? row.value : fallback;
}

export async function metaSet(key, value) {
  return put('meta', { key, value });
}

export function uuid() {
  if (crypto.randomUUID) return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}