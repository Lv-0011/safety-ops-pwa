import { all, del, put, clear, queueAll, queueRemove } from './db.js';
import { api, getToken, getUser, setSession, clearSession, isOnline } from './api.js';
import * as v from './views.js';

const TITLES = {
  home: '安全作业通', sop: 'SOP 库', jsa: '作业前风险分析', permit: '作业票', hazard: '隐患随手拍',
  people: '人员管理', settings: '设置', me: '我的', login: '登录', audit: '操作记录',
};

const viewEl = document.getElementById('view');
const syncDot = document.getElementById('syncDot');
const syncText = document.getElementById('syncText');
const pageTitle = document.getElementById('pageTitle');

/* ---------------- 同步引擎 ---------------- */

function setSyncState(state, text) {
  syncDot.className = 'dot ' + (state === 'ok' ? '' : state);
  syncText.textContent = text;
}

const STORE_MAP = {
  sops: 'sops', jsas: 'jsas', permits: 'permits', hazards: 'hazards',
  certificates: 'certificates', training: 'training', people: 'people',
};

const ENTITY_STORE = {
  jsa: 'jsas', permit: 'permits', hazard: 'hazards',
  certificate: 'certificates', training: 'training', user: 'people',
};

// 清掉本机所有业务缓存和离线队列。换人登录 / 退出登录时必须调用，
// 否则上一个用户的隐患照片、未上传操作会跟着下一个人的账号跑到服务器上。
async function wipeLocal() {
  for (const store of Object.values(STORE_MAP)) await clear(store);
  await clear('queue');
  await clear('meta');
  localStorage.removeItem('safetyops.lastSync');
  localStorage.removeItem('safetyops.resetToken');
}

async function applyPull(data) {
  for (const [field, store] of Object.entries(STORE_MAP)) {
    const items = data.data[field] || [];
    if (!items.length) continue;
    const existing = await all(store);
    const byCuuid = new Map(existing.filter((r) => r.client_uuid).map((r) => [r.client_uuid, r.key]));
    for (const it of items) {
      if (it.client_uuid && byCuuid.has(it.client_uuid)) {
        await del(store, byCuuid.get(it.client_uuid)); // 本地待同步记录被服务端版本替换
      }
      await put(store, { ...it, key: `id:${it.id}` });
    }
  }
  for (const d of data.deleted || []) {
    const store = ENTITY_STORE[d.entity];
    if (store) await del(store, `id:${d.id}`);
  }
  localStorage.setItem('safetyops.lastSync', data.server_time);
}

let syncing = false;

async function sync(manual = false) {
  if (syncing) return;
  if (!getToken()) return;
  if (!isOnline()) {
    setSyncState('offline', '离线');
    if (manual) v.toast('当前离线，数据已保存在本机');
    return;
  }
  syncing = true;
  setSyncState('busy', '同步中');
  try {
    // 1. 先推本地队列
    const ops = await queueAll();
    if (ops.length) {
      const payload = ops.map(({ key, queued_at, attempts, last_error, ...rest }) => rest);
      const res = await api.push(payload);
      let dead = 0;
      for (const r of res.results) {
        if (r.result === 'ok') { await queueRemove(r.client_uuid); continue; }
        // 失败重试 5 次还不成功就停止重试，避免一条坏数据卡住整个队列
        const op = ops.find((o) => o.client_uuid === r.client_uuid);
        const attempts = ((op && op.attempts) || 0) + 1;
        if (attempts >= 5) {
          await queueRemove(r.client_uuid);
          dead += 1;
        } else if (op) {
          await put('queue', { ...op, attempts, last_error: r.message || '上传失败' });
        }
      }
      if (dead) v.toast(`${dead} 条记录上传失败已停止重试，内容仍保存在本机`);
      else if (res.results.some((r) => r.result !== 'ok')) v.toast('部分记录上传失败，稍后重试');
    }

    // 2. 再拉增量（首次为全量），服务端分页就循环拉完
    const since = localStorage.getItem('safetyops.lastSync');
    let data = await api.pull(since || undefined);
    if (data.reset_token && localStorage.getItem('safetyops.resetToken') !== data.reset_token) {
      localStorage.setItem('safetyops.resetToken', data.reset_token);
      await wipeLocal();
      localStorage.setItem('safetyops.resetToken', data.reset_token);
      data = await api.pull(undefined);
      if (manual) v.toast('服务端数据已重置，本地缓存已清空');
    }
    await applyPull(data);

    let guard = 0;
    while (data.truncated && data.next_since && guard < 50) {
      data = await api.pull(data.next_since);
      await applyPull(data);
      guard += 1;
    }

    setSyncState('ok', '已同步');
    if (manual) v.toast(`同步完成 ${new Date().toLocaleTimeString('zh-CN', { hour12: false })}`);
    await render();
  } catch (err) {
    console.error(err);
    setSyncState('offline', '同步失败');
    if (String(err.message || '').includes('登录已过期')) {
      clearSession();
      render();
      return;
    }
    if (manual) v.toast(err.message || '同步失败');
  } finally {
    syncing = false;
  }
}

/* ---------------- 路由 ---------------- */

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  const parts = raw.split('/').filter(Boolean).map(decodeURIComponent);
  if (!parts.length) return { name: 'home', params: [] };
  return { name: parts[0], params: parts.slice(1) };
}

async function render() {
  const user = getUser();
  const { name, params } = parseHash();

  if (!user) {
    pageTitle.textContent = '登录';
    v.renderLogin(viewEl);
    document.getElementById('tabbar').style.display = 'none';
    document.getElementById('syncBtn').style.visibility = 'hidden';
    document.getElementById('settingsBtn').style.display = 'none';
    return;
  }
  document.getElementById('tabbar').style.display = '';
  document.getElementById('syncBtn').style.visibility = '';
  document.getElementById('settingsBtn').style.display = '';

  const sub = params[0];
  pageTitle.textContent = TITLES[name] || '安全作业通';
  document.querySelectorAll('.tabbar a').forEach((a) => {
    a.classList.toggle('active', a.dataset.tab === name || (name === 'jsa' && a.dataset.tab === 'home'));
  });

  try {
    if (name === 'home') await v.renderHome(viewEl);
    else if (name === 'sop') {
      if (sub === 'view') await v.renderSopDetail(viewEl, params[1]);
      else if (sub === 'new') v.renderSopForm(viewEl);
      else if (sub === 'edit') await v.renderSopForm(viewEl, params[1]);
      else await v.renderSopList(viewEl);
    } else if (name === 'jsa') {
      if (sub === 'new') v.renderJsaNew(viewEl);
      else if (sub === 'view') await v.renderJsaDetail(viewEl, params[1]);
      else await v.renderJsaList(viewEl);
    } else if (name === 'permit') {
      if (sub === 'new') v.renderPermitNew(viewEl);
      else if (sub === 'view') await v.renderPermitDetail(viewEl, params[1]);
      else await v.renderPermitList(viewEl);
    } else if (name === 'hazard') {
      if (sub === 'new') v.renderHazardNew(viewEl);
      else if (sub === 'view') await v.renderHazardDetail(viewEl, params[1]);
      else await v.renderHazardList(viewEl);
    } else if (name === 'people') {
      if (sub === 'new') v.renderPersonNew(viewEl);
      else if (sub === 'view') await v.renderPersonDetail(viewEl, params[1]);
      else if (params[1] === 'cert') v.renderPersonCertNew(viewEl, params[0]);
      else if (params[1] === 'edit') await v.renderPersonEdit(viewEl, params[0]);
      else if (params[1] === 'certedit') await v.renderPersonCertEdit(viewEl, params[0], params[2]);
      else await v.renderPeople(viewEl);
    } else if (name === 'settings') await v.renderSettings(viewEl);
    else if (name === 'audit') await v.renderAudit(viewEl);
    else if (name === 'me') await v.renderMe(viewEl);
    else { location.hash = '#/home'; }
  } catch (err) {
    console.error(err);
    viewEl.innerHTML = `<div class="empty">页面加载失败：${err.message}</div>`;
  }
  window.scrollTo(0, 0);
}

/* ---------------- 全局钩子 ---------------- */

window.__sync = sync;
window.__render = render;
window.__setSession = async (token, user) => {
  const previous = getUser();
  // 同一台设备换人登录：先把上一个人的缓存和待上传队列清掉
  if (previous && previous.id !== user.id) {
    await wipeLocal();
  } else {
    localStorage.removeItem('safetyops.lastSync');
  }
  setSession(token, user);
  location.hash = '#/home';
  await render();
  sync();
};
window.__logout = async () => {
  await wipeLocal();
  clearSession();
  location.hash = '#/login';
  render();
};

window.addEventListener('hashchange', render);
window.addEventListener('online', () => { setSyncState('busy', '恢复连接'); sync(); });
window.addEventListener('offline', () => setSyncState('offline', '离线'));

document.getElementById('syncBtn').addEventListener('click', () => sync(true));
document.getElementById('settingsBtn').addEventListener('click', () => { location.hash = '#/settings'; });

/* ---------------- 版本更新提示 ---------------- */

function showUpdateBar() {
  if (document.getElementById('updateBar')) return;
  const bar = document.createElement('div');
  bar.id = 'updateBar';
  bar.setAttribute('role', 'status');
  bar.style.cssText = 'position:fixed;left:12px;right:12px;bottom:78px;z-index:60;background:#0f3d63;color:#fff;'
    + 'padding:10px 14px;border-radius:12px;display:flex;justify-content:space-between;align-items:center;'
    + 'gap:12px;font-size:13px;box-shadow:0 8px 24px rgba(0,0,0,.25)';
  const text = document.createElement('span');
  text.textContent = '有新版本可用';
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.textContent = '立即更新';
  btn.style.cssText = 'background:#f0a020;color:#1a1a1a;border:0;border-radius:8px;padding:8px 12px;font-weight:600';
  btn.addEventListener('click', () => location.reload());
  bar.append(text, btn);
  document.body.appendChild(bar);
}

/* ---------------- 启动 ---------------- */

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').then((reg) => {
      reg.addEventListener('updatefound', () => {
        const installing = reg.installing;
        if (!installing) return;
        installing.addEventListener('statechange', () => {
          if (installing.state === 'installed' && navigator.serviceWorker.controller) {
            showUpdateBar();
          }
        });
      });
    }).catch((e) => console.warn('SW 注册失败', e));
  });
}

setSyncState(isOnline() ? 'ok' : 'offline', isOnline() ? '就绪' : '离线');
render();
if (getToken()) sync();
setInterval(() => { if (getToken() && document.visibilityState === 'visible') sync(); }, 120000);