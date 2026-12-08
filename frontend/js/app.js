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
      const payload = ops.map(({ key, queued_at, ...rest }) => rest);
      const res = await api.push(payload);
      for (const r of res.results) {
        if (r.result === 'ok') await queueRemove(r.client_uuid);
        else console.warn('同步失败', r);
      }
      const failed = res.results.filter((r) => r.result !== 'ok').length;
      if (failed) v.toast(`${failed} 条上传失败，稍后重试`);
    }

    // 2. 再拉增量（首次为全量）
    const since = localStorage.getItem('safetyops.lastSync');
    let data = await api.pull(since || undefined);
    // 服务端清过数据：本地缓存整体作废，重新全量拉
    if (data.reset_token && localStorage.getItem('safetyops.resetToken') !== data.reset_token) {
      localStorage.setItem('safetyops.resetToken', data.reset_token);
      for (const store of Object.values(STORE_MAP)) await clear(store);
      localStorage.removeItem('safetyops.lastSync');
      data = await api.pull(undefined);
      if (manual) v.toast('服务端数据已重置，本地缓存已清空');
    }
    await applyPull(data);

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
  setSession(token, user);
  localStorage.removeItem('safetyops.lastSync'); // 换人后重新全量拉取
  location.hash = '#/home';
  await render();
  sync();
};
window.__logout = () => {
  clearSession();
  location.hash = '#/login';
  render();
};
window.addEventListener('hashchange', render);
window.addEventListener('online', () => { setSyncState('busy', '恢复连接'); sync(); });
window.addEventListener('offline', () => setSyncState('offline', '离线'));

document.getElementById('syncBtn').addEventListener('click', () => sync(true));
document.getElementById('settingsBtn').addEventListener('click', () => { location.hash = '#/settings'; });

/* ---------------- 启动 ---------------- */

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((e) => console.warn('SW 注册失败', e));
  });
}

setSyncState(isOnline() ? 'ok' : 'offline', isOnline() ? '就绪' : '离线');
render();
if (getToken()) sync();
setInterval(() => { if (getToken() && document.visibilityState === 'visible') sync(); }, 120000);