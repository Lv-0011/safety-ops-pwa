// 所有页面：先读 IndexedDB 渲染，网络只用于同步，因此断网仍可浏览和填报
import { all, get, put, del, queueAdd, uuid } from './db.js';
import { api, getUser, isOnline, getToken, setSession } from './api.js';

export const PTW_TYPES = {
  hot_work: '动火作业', confined_space: '受限空间', work_at_height: '高处作业',
  temporary_power: '临时用电', lifting: '吊装作业', excavation: '动土作业',
  road_closure: '断路作业', blind: '盲板抽堵',
};

const LEVEL = { low: ['低风险', 'ok'], medium: ['中风险', 'warn'], high: ['高风险', 'danger'], critical: ['重大风险', 'danger'] };
const JSA_STATUS = { draft: ['草稿', ''], submitted: ['待审批', 'warn'], approved: ['已批准', 'ok'] };
const PTW_STATUS = {
  draft: ['草稿', ''], pending: ['待审批', 'warn'], approved: ['已批准', 'ok'],
  active: ['作业中', 'info'], closed: ['已关闭', ''], rejected: ['已驳回', 'danger'], expired: ['已过期', 'danger'],
};
const HZ_STATUS = {
  reported: ['待指派', 'warn'], assigned: ['已指派', ''], rectifying: ['整改中', 'info'],
  pending_verify: ['待验收', 'warn'], closed: ['已闭环', 'ok'],
};
const HZ_CATEGORY = ['设备设施', '消防', '用电', '防护装置', '人的行为', '作业环境'];
const HZ_SEVERITY = { general: ['一般', ''], major: ['较大', 'warn'], critical: ['重大', 'danger'] };

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const badge = (map, key) => {
  const [text, cls] = map[key] || [key || '-', ''];
  return `<span class="badge ${cls}">${esc(text)}</span>`;
};

// 与后端 auth.sign_role 同规则：负责人本人 → 作业负责人；监护人 → 监护人；班组长及以上 → 职务
function mySignRole(ownerName, guardianName, user) {
  const name = (user && user.name || '').trim();
  if (name && ownerName && name === String(ownerName).trim()) return '作业负责人';
  if (name && guardianName && name === String(guardianName).trim()) return '监护人';
  if (['supervisor', 'manager', 'admin'].includes(user && user.role)) return ROLE_CN[user.role] || user.role;
  return '';
}

const fmt = (v) => (v ? String(v).replace('T', ' ').slice(0, 16) : '-');
const dayLeft = (dateStr) => Math.ceil((new Date(dateStr + 'T00:00:00') - new Date(new Date().toDateString())) / 86400000);

// 上传的签名和照片需要登录才能看，<img> 带不了请求头，所以把 token 拼在 URL 上
export function fileUrl(path) {
  if (!path) return '';
  if (path.startsWith('data:') || path.startsWith('blob:')) return path;
  const url = path.startsWith('/uploads/') ? path : `/uploads/${path}`;
  const token = getToken();
  return token ? `${url}?t=${encodeURIComponent(token)}` : url;
}

export function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), 2200);
}

function mdToHtml(md) {
  const lines = String(md || '').split('\n');
  let html = '';
  let list = null;
  const flush = () => {
    if (list) { html += `<${list.tag}>${list.items.join('')}</${list.tag}>`; list = null; }
  };
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) { flush(); continue; }
    const img = line.match(/^!\[([^\]]*)\]\(([^)]+)\)$/);
    if (img) {
      flush();
      html += `<figure class="sop-fig"><img src="${esc(img[2])}" alt="${esc(img[1])}" loading="lazy" />${img[1] ? `<figcaption>${esc(img[1])}</figcaption>` : ''}</figure>`;
    }
    else if (line.startsWith('## ')) { flush(); html += `<h4>${esc(line.slice(3))}</h4>`; }
    else if (/^\d+\.\s/.test(line)) {
      if (!list || list.tag !== 'ol') { flush(); list = { tag: 'ol', items: [] }; }
      list.items.push(`<li>${esc(line.replace(/^\d+\.\s/, ''))}</li>`);
    } else if (line.startsWith('- ')) {
      if (!list || list.tag !== 'ul') { flush(); list = { tag: 'ul', items: [] }; }
      list.items.push(`<li>${esc(line.slice(2))}</li>`);
    } else { flush(); html += `<p>${esc(line)}</p>`; }
  }
  flush();
  return html;
}

async function listOf(store) {
  const rows = await all(store);
  return rows.map(({ key: k, ...rest }) => ({ ...rest, _key: k }))
    .sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
}

async function byKey(store, key) {
  const row = await get(store, key);
  if (!row) return null;
  const { key: k, ...rest } = row;
  return { ...rest, _key: k };
}

function enqueue(entity, payload) {
  const client_uuid = payload.client_uuid || uuid();
  const op = { client_uuid, entity, op: 'create', payload: { ...payload, client_uuid } };
  return queueAdd(op).then(() => client_uuid);
}

function localKey(client_uuid) { return `cuuid:${client_uuid}`; }

/* ---------------- 登录 ---------------- */

export function renderLogin(el) {
  el.innerHTML = `
    <div class="login-wrap">
      <div class="brand">
        <span class="logo">安</span>
        <div>
          <h1>安全作业通</h1>
          <div class="muted">SOP · JSA · 作业票 · 隐患 · 证书</div>
        </div>
      </div>
      <form id="loginForm">
        <div class="field">
          <label>账号</label>
          <input name="username" autocomplete="username" placeholder="请输入账号" required />
        </div>
        <div class="field">
          <label>密码</label>
          <input name="password" type="password" autocomplete="current-password" placeholder="请输入密码" required />
        </div>
        <button class="btn" type="submit">登录</button>
      </form>
      <div class="login-foot">账号由管理员在「设置 → 人员管理」中开通，忘记密码请联系管理员重置；管理员本人忘记，见 README「忘记密码怎么办」</div>
    </div>`;

  el.querySelector('#loginForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const btn = e.target.querySelector('button');
    btn.disabled = true;
    btn.textContent = '登录中…';
    try {
      const res = await api.login(fd.get('username').trim(), fd.get('password'));
      window.__setSession(res.token, res.user);
    } catch (err) {
      toast(err.message || '登录失败');
      btn.disabled = false;
      btn.textContent = '登录';
    }
  });
}

/* ---------------- 首页 ---------------- */

export async function renderHome(el) {
  const [hazards, permits, certs, sops, jsas] = await Promise.all([
    listOf('hazards'), listOf('permits'), listOf('certificates'), listOf('sops'), listOf('jsas'),
  ]);
  const user = getUser() || {};
  const open = hazards.filter((h) => h.status !== 'closed');
  const major = open.filter((h) => ['major', 'critical'].includes(h.severity));
  const running = permits.filter((p) => ['pending', 'approved', 'active'].includes(p.status));
  const expiring = certs.filter((c) => dayLeft(c.expires_on) <= 60).sort((a, b) => dayLeft(a.expires_on) - dayLeft(b.expires_on));

  const today = new Date();
  const dateStr = `${today.getMonth() + 1}月${today.getDate()}日 · ${'周日周一周二周三周四周五周六'.slice(today.getDay() * 2, today.getDay() * 2 + 2)}`;

  el.innerHTML = `
    <section class="hero">
      <div class="hero-date">${dateStr}</div>
      <div class="hero-greet">${esc(user.name || '你好')}，注意安全</div>
      <div class="hero-status"><span class="dot ${isOnline() ? '' : 'offline'}"></span>${isOnline() ? '在线 · 数据自动同步' : '离线中 · 先存本机，联网自动上传'}</div>
      <div class="hero-metrics">
        <div class="hm"><b class="${open.length ? 'hot' : ''}">${open.length}</b><span>未闭环隐患</span></div>
        <div class="hm"><b>${running.length}</b><span>进行中作业票</span></div>
        <div class="hm"><b>${expiring.length}</b><span>待续证</span></div>
      </div>
    </section>

    <div class="section-title">常用操作</div>
    <div class="quick">
      <a href="#/jsa/new"><span>🧾</span>作业前 JSA</a>
      <a href="#/permit/new"><span>📝</span>开作业票</a>
      <a href="#/hazard/new"><span>📷</span>隐患随手拍</a>
      <a href="#/sop"><span>📘</span>查 SOP</a>
    </div>

    ${expiring.length ? `
      <div class="section-title">证书到期提醒</div>
      ${expiring.slice(0, 4).map((c) => {
        const d = dayLeft(c.expires_on);
        return `<a class="list-item" href="#/me">
          <div class="main">
            <div class="title">${esc(c.name)}</div>
            <div class="sub">${c.holder ? esc(c.holder) + " · " : ""}到期 ${esc(c.expires_on)}</div>
          </div>
          <span class="badge ${d < 0 ? 'danger' : d <= 30 ? 'warn' : ''}">${d < 0 ? '已过期' : `剩 ${d} 天`}</span>
        </a>`;
      }).join('')}` : ''}

    <div class="section-title">待处理作业票${running.length ? `<span class="badge warn">${running.length}</span>` : ''}</div>
    ${running.length ? running.slice(0, 4).map((p) => `
      <a class="list-item" href="#/permit/view/${encodeURIComponent(p._key)}">
        <div class="main">
          <div class="title">${esc(p.title)}</div>
          <div class="sub">${esc(p.ptw_no || '待编号')} · ${esc(PTW_TYPES[p.ptype] || p.ptype)} · ${esc(p.area || '')}</div>
        </div>
        ${badge(PTW_STATUS, p.status)}
      </a>`).join('') : '<div class="empty">暂无进行中的作业票</div>'}

    <div class="section-title">最近 JSA</div>
    ${jsas.length ? jsas.slice(0, 3).map((j) => `
      <a class="list-item" href="#/jsa/view/${encodeURIComponent(j._key)}">
        <div class="main">
          <div class="title">${esc(j.task_name)}</div>
          <div class="sub">${esc(j.code || '待编号')} · ${esc(j.area || '')}</div>
        </div>
        ${badge(LEVEL, j.risk_level)}
      </a>`).join('') : '<div class="empty">暂无 JSA 记录</div>'}
  `;
}

/* ---------------- SOP ---------------- */

export async function renderSopList(el) {
  const sops = await listOf('sops');
  const cats = ['全部', ...Array.from(new Set(sops.map((s) => s.category)))];
  const me = getUser() || {};
  const canEdit = isManager(me);
  el.innerHTML = `
    <div class="search-row">
      <input id="sopSearch" placeholder="搜索 SOP 名称、编号或内容" />
      ${canEdit ? `<button class="add-btn" id="addSop" title="新增规程" aria-label="新增规程">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>
      </button>` : ''}
    </div>
    <div class="chips" id="sopCats">
      ${cats.map((c, i) => `<button class="chip ${i === 0 ? 'active' : ''}" data-cat="${esc(c)}">${esc(c)}</button>`).join('')}
    </div>
    <div id="sopList"></div>
    <div class="muted" style="text-align:center;margin-top:8px">全部 SOP 已缓存到本机，无网络也能查看</div>
  `;

  let cat = '全部';
  let kw = '';
  const draw = () => {
    const rows = sops.filter((s) => (cat === '全部' || s.category === cat)
      && (!kw || `${s.title}${s.code}${s.content}`.toLowerCase().includes(kw.toLowerCase())));
    el.querySelector('#sopList').innerHTML = rows.length ? rows.map((s) => `
      <a class="list-item" href="#/sop/view/${encodeURIComponent(s._key)}">
        <div class="main">
          <div class="title">${esc(s.title)}</div>
          <div class="sub">${esc(s.code)} · ${esc(s.version || '')} · ${esc(s.legal_basis || '')}</div>
        </div>
        <span class="badge info">${esc(s.category)}</span>
      </a>`).join('') : '<div class="empty">没有匹配的 SOP</div>';
  };
  draw();

  el.querySelector('#sopSearch').addEventListener('input', (e) => { kw = e.target.value.trim(); draw(); });
  const addBtn = el.querySelector('#addSop');
  if (addBtn) addBtn.addEventListener('click', () => { location.hash = '#/sop/new'; });
  el.querySelector('#sopCats').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    cat = b.dataset.cat;
    el.querySelectorAll('.chip').forEach((c) => c.classList.toggle('active', c === b));
    draw();
  });
}

export async function renderSopDetail(el, key) {
  const sop = await byKey('sops', key);
  if (!sop) { el.innerHTML = '<div class="empty">SOP 不存在或尚未同步</div>'; return; }
  el.innerHTML = `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px">
        <div class="badge info">${esc(sop.category)}</div>
        ${isManager(getUser() || {}) ? `<button class="person-edit" data-edit-inline="sop">编辑规程</button>
        <button class="person-edit" data-sop-history="1">历史版本</button>` : ''}
      </div>
      <h3 style="margin-top:8px">${esc(sop.title)}</h3>
      <div class="muted">${esc(sop.code)} · ${esc(sop.version)} · 责任部门 ${esc(sop.owner || '-')}</div>
      <div class="kv"><span class="k">适用范围</span><span class="v">${esc(sop.scope || '-')}</span></div>
      <div class="kv"><span class="k">编制依据</span><span class="v">${esc(sop.legal_basis || '-')}</span></div>
      <div class="kv"><span class="k">下次复审</span><span class="v">${esc(sop.review_due || '-')}</span></div>
    </div>

    <div class="card">
      <h3>关键控制点</h3>
      <ol style="padding-left:20px;margin:6px 0">${(sop.key_points || []).map((p) => `<li>${esc(p)}</li>`).join('')}</ol>
      <div class="section-title" style="margin:12px 0 6px">必需劳保用品</div>
      <div>${(sop.ppe || []).map((p) => `<span class="badge info" style="margin:0 6px 6px 0">${esc(p)}</span>`).join('')}</div>
    </div>

    <div class="card prose">${mdToHtml(sop.content)}</div>
    <div class="muted" style="text-align:center">离线可查 · 版本 ${esc(sop.version)}</div>
  `;

  const editBtn = el.querySelector('[data-edit-inline="sop"]');
  if (editBtn) editBtn.addEventListener('click', () => {
    location.hash = `#/sop/edit/${encodeURIComponent(sop.id)}`;
  });
  const hisBtn = el.querySelector('[data-sop-history]');
  if (hisBtn) hisBtn.addEventListener('click', () => openSopHistory(sop));
}

const SOP_CATEGORIES = ['动火作业', '受限空间', '高处作业', '临时用电', '机械作业', '吊装作业', '通用'];

export async function renderSopForm(el, id) {
  const me = getUser() || {};
  if (!isManager(me)) { el.innerHTML = '<div class="empty">无权限</div>'; return; }

  let sop = null;
  if (id) {
    try {
      sop = await api.sop(id);
    } catch (err) {
      el.innerHTML = `<div class="empty">${esc(err.message || '加载失败')}</div>`;
      return;
    }
  }
  const isEdit = !!sop;
  const v = sop || {};

  el.innerHTML = `
    <form id="sopForm">
      <div class="card">
        <div class="field"><label>规程编号 *</label><input name="code" value="${esc(v.code || '')}" placeholder="如 SOP-HOT-006" /></div>
        <div class="field"><label>规程名称 *</label><input name="title" value="${esc(v.title || '')}" placeholder="如 动火作业安全操作规程" /></div>
        <div class="field"><label>作业类别 *</label>
          <select name="category">
            ${SOP_CATEGORIES.map((c) => `<option value="${esc(c)}"${c === v.category ? ' selected' : ''}>${esc(c)}</option>`).join('')}
          </select>
        </div>
        <div class="field"><label>版本</label><input name="version" value="${esc(v.version || 'v1.0')}" /></div>
        <div class="field"><label>适用范围</label><input name="scope" value="${esc(v.scope || '')}" placeholder="如 全厂动火作业" /></div>
        <div class="field"><label>编制依据</label><input name="legal_basis" value="${esc(v.legal_basis || '')}" placeholder="如 GB 30871-2022" /></div>
        <div class="field"><label>责任部门 / 负责人</label><input name="owner" value="${esc(v.owner || '')}" placeholder="如 安全部 王建国" /></div>
        <div class="field"><label>下次复审日期</label><input name="review_due" type="date" value="${esc(v.review_due || '')}" /></div>
      </div>

      <div class="section-title">正文</div>
      <div class="card">
        <div class="field">
          <label>操作规程（每行一段，可用「## 小标题」「1. 步骤」「- 要点」）</label>
          <textarea name="content" id="sopContent" rows="10" placeholder="## 作业前准备&#10;1. 办理动火作业票&#10;- 清理 15 米内可燃物">${esc(v.content || '')}</textarea>
        </div>
        <div class="btn-row" style="margin:0">
          <button class="btn secondary" type="button" id="pickImg">插入图片</button>
          <button class="btn ghost" type="button" id="previewBtn">预览</button>
        </div>
        <input type="file" id="imgFile" accept="image/*" style="display:none" />
        <div class="muted" style="margin-top:8px">图片会插到正文末尾，可配合「## 现场示意」当配图；单张不超过 5MB。</div>
        <div id="imgPreview" class="sop-img-preview"></div>
      </div>

      <div class="section-title">关键控制点</div>
      <div class="card">
        <div class="field"><label>每行一条</label>
          <textarea name="key_points" rows="4" placeholder="必须先通风 15 分钟&#10;动火前气体检测合格">${esc((v.key_points || []).join('\n'))}</textarea>
        </div>
      </div>

      <div class="section-title">必需劳保用品</div>
      <div class="card">
        <div class="field"><label>用顿号或逗号分隔</label>
          <input name="ppe" value="${esc((v.ppe || []).join('、'))}" placeholder="安全帽、防护眼镜、阻燃服" />
        </div>
      </div>

      <div id="previewBox"></div>

      <div class="btn-row">
        <button class="btn secondary" type="button" id="cancelBtn">取消</button>
        <button class="btn" type="submit" id="saveBtn">${isEdit ? '保存修改' : '创建规程'}</button>
      </div>
    </form>
  `;

  const contentEl = el.querySelector('#sopContent');
  const fileEl = el.querySelector('#imgFile');
  const previewWrap = el.querySelector('#imgPreview');

  el.querySelector('#cancelBtn').addEventListener('click', () => {
    location.hash = isEdit ? `#/sop/view/id%3A${sop.id}` : '#/sop';
  });

  el.querySelector('#pickImg').addEventListener('click', () => fileEl.click());

  fileEl.addEventListener('change', async () => {
    const file = fileEl.files && fileEl.files[0];
    if (!file) return;
    if (!file.type.startsWith('image/')) { toast('只能选图片'); return; }
    try {
      toast('图片处理中…');
      const dataUrl = await compressImage(file, 1280, 0.8);
      const res = await api.uploadSopImage(dataUrl);
      const caption = prompt('图片说明（可留空）', '') || '';
      const block = `
![${caption}](${res.url})
`;
      const start = contentEl.selectionStart ?? contentEl.value.length;
      contentEl.value = contentEl.value.slice(0, start) + block + contentEl.value.slice(start);
      previewWrap.innerHTML += `<img src="${esc(res.url)}" alt="${esc(caption)}" />`;
      toast('图片已插入正文末尾');
    } catch (err) { toast(err.message); }
    fileEl.value = '';
  });

  el.querySelector('#previewBtn').addEventListener('click', () => {
    const box = el.querySelector('#previewBox');
    box.innerHTML = box.innerHTML ? '' : `<div class="section-title">预览</div><div class="card prose">${mdToHtml(contentEl.value)}</div>`;
  });

  el.querySelector('#sopForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    const code = f.code.value.trim();
    const title = f.title.value.trim();
    if (!code) { toast('编号不能为空'); return; }
    if (!title) { toast('名称不能为空'); return; }
    if (!contentEl.value.trim()) { toast('正文不能为空'); return; }
    const body = {
      code, title,
      category: f.category.value,
      version: f.version.value.trim() || 'v1.0',
      scope: f.scope.value.trim(),
      legal_basis: f.legal_basis.value.trim(),
      owner: f.owner.value.trim(),
      review_due: f.review_due.value || null,
      content: contentEl.value,
      key_points: f.key_points.value.split('\n').map((x) => x.trim()).filter(Boolean),
      ppe: f.ppe.value.split(/[、,，\s]+/).map((x) => x.trim()).filter(Boolean),
    };
    try {
      const saved = isEdit ? await api.updateSop(sop.id, body) : await api.createSop(body);
      toast(isEdit ? '规程已更新' : '规程已创建');
      await window.__sync(true);
      location.hash = `#/sop/view/id%3A${saved.id}`;
    } catch (err) { toast(err.message); }
  });
}

/* ---------------- JSA ---------------- */

export async function renderJsaList(el) {
  const jsas = await listOf('jsas');
  el.innerHTML = `
    <div style="margin-bottom:14px"><a class="btn" href="#/jsa/new">+ 新建作业前风险分析</a></div>
    ${jsas.length ? jsas.map((j) => `
      <a class="list-item" href="#/jsa/view/${encodeURIComponent(j._key)}">
        <div class="main">
          <div class="title">${esc(j.task_name)}</div>
          <div class="sub">${esc(j.code || '待编号')} · ${esc(j.area || '')} · ${esc(fmt(j.work_date || j.created_at))}</div>
        </div>
        <div style="display:flex;flex-direction:column;gap:4px;align-items:flex-end">
          ${badge(LEVEL, j.risk_level)}${badge(JSA_STATUS, j.status)}
        </div>
      </a>`).join('') : '<div class="empty">还没有 JSA 记录，先建一条试试</div>'}
  `;
}

function stepRowHtml(i, s = {}) {
  return `<div class="step-row" data-i="${i}">
    <div class="step-head"><strong>步骤 ${i + 1}</strong><button type="button" class="btn ghost rm" style="width:auto;padding:2px 10px;font-size:12px">删除</button></div>
    <div class="field" style="margin-bottom:8px"><input class="s-step" placeholder="作业步骤，如：拆卸法兰螺栓" value="${esc(s.step || '')}" /></div>
    <div class="grid2" style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
      <input class="s-hazard" placeholder="危害因素" value="${esc(s.hazard || '')}" />
      <input class="s-consequence" placeholder="可能后果" value="${esc(s.consequence || '')}" />
      <select class="s-likelihood">${[1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${s.likelihood == n ? 'selected' : ''}>可能性 ${n}</option>`).join('')}</select>
      <select class="s-severity">${[1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${s.severity == n ? 'selected' : ''}>严重性 ${n}</option>`).join('')}</select>
    </div>
    <div class="field" style="margin:8px 0 0"><input class="s-controls" placeholder="控制措施（工程/管理/PPE）" value="${esc(s.controls || '')}" /></div>
  </div>`;
}

export function renderJsaNew(el) {
  el.innerHTML = `
    <form id="jsaForm">
      <div class="card">
        <div class="field"><label>作业任务名称 *</label><input name="task_name" required placeholder="如：3# 储罐人孔法兰更换" /></div>
        <div class="field"><label>作业区域</label><input name="area" placeholder="如：罐区 B 区" /></div>
        <div class="field"><label>作业日期</label><input name="work_date" type="date" value="${new Date().toISOString().slice(0, 10)}" /></div>
      </div>

      <div class="section-title">作业步骤与风险（L×S，5 以上需重点管控）</div>
      <div class="steps" id="steps">${stepRowHtml(0)}${stepRowHtml(1)}</div>
      <button type="button" class="btn secondary" id="addStep">+ 添加步骤</button>

      <div class="card" style="margin-top:14px">
        <div class="kv"><span class="k">本地计算风险等级</span><span class="v" id="riskPreview">-</span></div>
        <div class="muted" style="margin-top:6px">提交后进入待审批，班组长或安全员在系统中确认签字。</div>
      </div>

      <div class="btn-row">
        <button class="btn secondary" type="button" onclick="location.hash='#/jsa'">取消</button>
        <button class="btn" type="submit">提交 JSA</button>
      </div>
    </form>
  `;

  const box = el.querySelector('#steps');
  const refresh = () => {
    box.querySelectorAll('.step-row').forEach((row, i) => { row.querySelector('strong').textContent = `步骤 ${i + 1}`; });
    let top = 0;
    box.querySelectorAll('.step-row').forEach((row) => {
      top = Math.max(top, Number(row.querySelector('.s-likelihood').value) * Number(row.querySelector('.s-severity').value));
    });
    const level = top >= 15 ? 'critical' : top >= 9 ? 'high' : top >= 4 ? 'medium' : 'low';
    el.querySelector('#riskPreview').innerHTML = badge(LEVEL, level);
  };

  el.querySelector('#addStep').addEventListener('click', () => {
    box.insertAdjacentHTML('beforeend', stepRowHtml(box.children.length));
    refresh();
  });
  box.addEventListener('click', (e) => {
    if (e.target.classList.contains('rm')) {
      if (box.children.length <= 1) return toast('至少保留一个步骤');
      e.target.closest('.step-row').remove();
      refresh();
    }
  });
  box.addEventListener('change', refresh);
  refresh();

  el.querySelector('#jsaForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    const steps = Array.from(box.querySelectorAll('.step-row')).map((row, i) => ({
      seq: i + 1,
      step: row.querySelector('.s-step').value.trim(),
      hazard: row.querySelector('.s-hazard').value.trim(),
      consequence: row.querySelector('.s-consequence').value.trim(),
      likelihood: Number(row.querySelector('.s-likelihood').value),
      severity: Number(row.querySelector('.s-severity').value),
      controls: row.querySelector('.s-controls').value.trim(),
    })).filter((s) => s.step);

    if (!steps.length) return toast('至少填写一个作业步骤');

    let top = 0;
    steps.forEach((s) => { top = Math.max(top, s.likelihood * s.severity); });
    const risk_level = top >= 15 ? 'critical' : top >= 9 ? 'high' : top >= 4 ? 'medium' : 'low';
    const client_uuid = uuid();
    const payload = {
      client_uuid,
      task_name: f.task_name.value.trim(),
      area: f.area.value.trim(),
      department: (getUser() || {}).department || '',
      work_date: f.work_date.value,
      steps,
      risk_level,
      status: 'submitted',
    };

    await put('jsas', {
      key: localKey(client_uuid), ...payload, code: '', created_at: new Date().toISOString(),
      pending: true,
    });
    await enqueue('jsa', payload);
    toast('已保存到本机，联网后自动上传');
    location.hash = '#/jsa';
    window.__sync && window.__sync();
  });
}

export async function renderJsaDetail(el, key) {
  const jsa = await byKey('jsas', key);
  if (!jsa) { el.innerHTML = '<div class="empty">记录不存在</div>'; return; }
  const user = getUser() || {};
  const canApprove = ['supervisor', 'manager', 'admin'].includes(user.role) && jsa.status === 'submitted' && jsa.id;
  const jsaSignRole = user.role === 'worker' ? '' : mySignRole(jsa.created_by, null, user);
  const canSignJsa = !!jsa.id && !!jsaSignRole;

  el.innerHTML = `
    <div class="card">
      <div style="display:flex;gap:8px;margin-bottom:8px">${badge(LEVEL, jsa.risk_level)}${badge(JSA_STATUS, jsa.status)}${jsa.pending ? '<span class="badge warn">待同步</span>' : ''}</div>
      <h3>${esc(jsa.task_name)}</h3>
      <div class="kv"><span class="k">编号</span><span class="v">${esc(jsa.code || '同步后生成')}</span></div>
      <div class="kv"><span class="k">区域</span><span class="v">${esc(jsa.area || '-')}</span></div>
      <div class="kv"><span class="k">作业日期</span><span class="v">${esc(jsa.work_date || '-')}</span></div>
      <div class="kv"><span class="k">编制人</span><span class="v">${esc(jsa.created_by || '-')}</span></div>
      ${jsa.approved_by ? `<div class="kv"><span class="k">审批人</span><span class="v">${esc(jsa.approved_by)} · ${esc(fmt(jsa.approved_at))}</span></div>` : ''}
    </div>

    <div class="section-title">风险分析明细</div>
    ${(jsa.steps || []).map((s) => `
      <div class="card">
        <div style="font-weight:600;margin-bottom:6px">${s.seq}. ${esc(s.step)}</div>
        <div class="kv"><span class="k">危害</span><span class="v">${esc(s.hazard || '-')}</span></div>
        <div class="kv"><span class="k">后果</span><span class="v">${esc(s.consequence || '-')}</span></div>
        <div class="kv"><span class="k">L × S</span><span class="v">${esc(s.likelihood)} × ${esc(s.severity)} = <strong>${esc(Number(s.likelihood) * Number(s.severity))}</strong></span></div>
        <div class="kv"><span class="k">控制措施</span><span class="v">${esc(s.controls || '-')}</span></div>
      </div>`).join('')}

    ${(jsa.signatures || []).length ? `
      <div class="section-title">签字记录</div>
      ${(jsa.signatures || []).map((g) => `
        <div class="card">
          <div class="muted">${esc(g.role)} · ${esc(g.name)} · ${esc(g.at)}</div>
          <img class="sign-img" src="${esc(fileUrl(g.path))}" alt="签名" />
        </div>`).join('')}` : ''}

    <div class="btn-row" style="flex-wrap:wrap">
      ${canSignJsa ? `<button class="btn ghost" style="flex:1" id="jsaSign">现场签字（${esc(jsaSignRole)}）</button>` : ''}
      ${jsa.id ? `<button class="btn secondary" style="flex:1" id="jsaPdf">下载 PDF</button>` : ''}
    </div>
    ${canApprove ? `<div class="btn-row">
      <button class="btn secondary" id="reject">驳回</button>
      <button class="btn" id="approve">签字并批准</button>
    </div>` : ''}
  `;

  const signBtn = el.querySelector('#jsaSign');
  if (signBtn) signBtn.addEventListener('click', async () => {
    const img = await openSignPad({ title: `${jsaSignRole}签字`, role: jsaSignRole, name: user.name });
    if (!img) return;
    try {
      await api.jsaSign(jsa.id, jsaSignRole, user.name, img);
      toast('已签字');
      await window.__sync();
      window.__render && window.__render();
    } catch (err) { toast(err.message); }
  });

  const pdfBtn = el.querySelector('#jsaPdf');
  if (pdfBtn) pdfBtn.addEventListener('click', () => downloadPdf(`/api/jsa/${jsa.id}/pdf`, `JSA-${jsa.code || jsa.id}.pdf`));

  if (canApprove) {
    const act = async (approved) => {
      try {
        await api.jsaApprove(jsa.id, approved);
        toast(approved ? '已签批' : '已驳回');
        await window.__sync();
        window.__render && window.__render();
      } catch (err) { toast(err.message); }
    };
    el.querySelector('#approve').addEventListener('click', () => act(true));
    el.querySelector('#reject').addEventListener('click', () => act(false));
  }
}

/* ---------------- 作业票 ---------------- */

export async function renderPermitList(el) {
  const permits = await listOf('permits');
  const filters = [['', '全部'], ['pending', '待审批'], ['approved', '待开工'], ['active', '作业中'], ['closed', '已关闭']];
  el.innerHTML = `
    <div style="margin-bottom:14px"><a class="btn" href="#/permit/new">+ 申请作业票</a></div>
    <div class="chips" id="ptwFilters">
      ${filters.map(([v, t], i) => `<button class="chip ${i === 0 ? 'active' : ''}" data-s="${v}">${t}</button>`).join('')}
    </div>
    <div id="ptwList"></div>
  `;
  let status = '';
  const draw = () => {
    const rows = permits.filter((p) => !status || p.status === status);
    el.querySelector('#ptwList').innerHTML = rows.length ? rows.map((p) => `
      <a class="list-item" href="#/permit/view/${encodeURIComponent(p._key)}">
        <div class="main">
          <div class="title">${esc(p.title)}</div>
          <div class="sub">${esc(p.ptw_no || '待编号')} · ${esc(PTW_TYPES[p.ptype] || p.ptype)} · ${esc(p.area || '')}</div>
        </div>
        ${badge(PTW_STATUS, p.status)}
      </a>`).join('') : '<div class="empty">没有符合条件的作业票</div>';
  };
  draw();
  el.querySelector('#ptwFilters').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    status = b.dataset.s;
    el.querySelectorAll('.chip').forEach((c) => c.classList.toggle('active', c === b));
    draw();
  });
}

const PTW_CHECKLIST = {
  hot_work: ['动火作业票已办理', '周边 15m 可燃物已清理', '可燃气体检测合格', '消防器材到位', '监火人已指定'],
  confined_space: ['作业票已审批', '强制通风不少于 15 分钟', '四合一检测仪在校准有效期', '三脚架、安全绳到位', '监护人已到位'],
  work_at_height: ['高处作业票已办理', '安全带检验合格', '脚手架/升降平台验收挂牌', '下方警戒区已设置'],
  temporary_power: ['临时用电票已办理', '漏电保护器测试合格', '电缆架空敷设无破损', '一机一闸一漏一箱'],
  lifting: ['吊装方案已审批', '司索工持证', '吊索具检查合格', '警戒区已设置'],
  excavation: ['动土作业票已办理', '地下管线已确认', '放坡或支护到位', '临边防护已设置'],
  road_closure: ['断路作业票已办理', '绕行路线已公告', '警示标志、夜间警示灯到位'],
  blind: ['盲板抽堵票已办理', '管线已泄压排空', '盲板规格核对无误', '作业人员佩戴防毒面具'],
};

export function renderPermitNew(el) {
  const types = Object.entries(PTW_TYPES);
  el.innerHTML = `
    <form id="ptwForm">
      <div class="card">
        <div class="field"><label>作业类型 *</label>
          <div class="chips" id="typeChips">
            ${types.map(([v, t], i) => `<button type="button" class="chip ${i === 0 ? 'active' : ''}" data-t="${v}">${t}</button>`).join('')}
          </div>
          <input type="hidden" name="ptype" value="hot_work" />
        </div>
        <div class="field"><label>作业内容 *</label><input name="title" placeholder="如：罐区 B 区管道补焊" /></div>
        <div class="field"><label>作业区域 *</label><input name="area" placeholder="如：罐区 B 区" /></div>
        <div class="field"><label>监护人 *</label><input name="guardian" placeholder="监护人姓名" /></div>
        <div class="field"><label>有效时长（小时）*</label><input name="hours" type="number" value="8" step="1" placeholder="1–72" /></div>
      </div>

      <div class="card" id="gasCard">
        <h3>气体检测（作业前 30 分钟内）</h3>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
          <div class="field" style="margin:0"><label>氧含量 %</label><input name="o2" type="number" step="0.1" value="20.9" /></div>
          <div class="field" style="margin:0"><label>可燃气体 LEL %</label><input name="lel" type="number" step="0.1" value="0" /></div>
          <div class="field" style="margin:0"><label>硫化氢 ppm</label><input name="h2s" type="number" step="1" value="0" /></div>
          <div class="field" style="margin:0"><label>一氧化碳 ppm</label><input name="co" type="number" step="1" value="0" /></div>
        </div>
      </div>

      <div class="card">
        <h3>安全措施确认</h3>
        <div id="checkBox"></div>
      </div>

      <div class="btn-row">
        <button class="btn secondary" type="button" onclick="location.hash='#/permit'">取消</button>
        <button class="btn accent" type="submit">提交审批</button>
      </div>
    </form>
  `;

  let ptype = 'hot_work';
  const drawChecklist = () => {
    el.querySelector('#checkBox').innerHTML = (PTW_CHECKLIST[ptype] || []).map((item, i) => `
      <label class="check-item"><input type="checkbox" data-i="${i}" /> <span>${esc(item)}</span></label>`).join('');
    el.querySelector('#gasCard').style.display = ['hot_work', 'confined_space'].includes(ptype) ? '' : 'none';
  };
  drawChecklist();

  el.querySelector('#typeChips').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    ptype = b.dataset.t;
    el.querySelector('input[name=ptype]').value = ptype;
    el.querySelectorAll('#typeChips .chip').forEach((c) => c.classList.toggle('active', c === b));
    drawChecklist();
  });

  el.querySelector('#ptwForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;

    // 作业信息四项必填：作业内容 / 作业区域 / 监护人 / 有效时长
    const requiredFields = [
      ['title', '作业内容'], ['area', '作业区域'], ['guardian', '监护人'], ['hours', '有效时长'],
    ];
    for (const [name, label] of requiredFields) {
      const input = f.querySelector(`[name=${name}]`);
      if (!input.value.trim()) {
        toast(`请填写${label}`);
        input.focus();
        input.style.borderColor = '#d9453d';
        setTimeout(() => { input.style.borderColor = ''; }, 1600);
        return;
      }
    }
    const hours = Number(f.hours.value);
    if (!(hours >= 1 && hours <= 72)) {
      toast('有效时长需在 1–72 小时之间');
      f.hours.focus();
      return;
    }

    const items = PTW_CHECKLIST[ptype] || [];
    const checklist = items.map((item, i) => ({
      item, checked: !!el.querySelector(`#checkBox input[data-i="${i}"]`)?.checked,
      by: (getUser() || {}).name || '',
    }));
    const now = new Date();
    const validTo = new Date(now.getTime() + Number(f.hours.value || 8) * 3600 * 1000);
    const client_uuid = uuid();
    const payload = {
      client_uuid,
      ptype,
      title: f.title.value.trim(),
      area: f.area.value.trim(),
      guardian: f.guardian.value.trim(),
      valid_from: now.toISOString(),
      valid_to: validTo.toISOString(),
      checklist,
      gas_test: ['hot_work', 'confined_space'].includes(ptype) ? {
        o2: Number(f.o2.value), lel: Number(f.lel.value), h2s: Number(f.h2s.value), co: Number(f.co.value),
        at: now.toISOString().slice(0, 16),
      } : {},
    };

    await put('permits', {
      key: localKey(client_uuid), ...payload, ptw_no: '', status: 'pending',
      approvals: [], applicant: (getUser() || {}).name, created_at: now.toISOString(), pending: true,
    });
    await enqueue('permit', payload);
    toast('作业票已提交，等待审批');
    location.hash = '#/permit';
    window.__sync && window.__sync();
  });
}

export async function renderPermitDetail(el, key) {
  const p = await byKey('permits', key);
  if (!p) { el.innerHTML = '<div class="empty">作业票不存在</div>'; return; }
  const user = getUser() || {};
  const manager = ['supervisor', 'manager', 'admin'].includes(user.role);
  const signRole = user.role === 'worker' ? '' : mySignRole(p.applicant, p.guardian, user);
  const canSign = !!p.id && !!signRole;
  const actions = [];
  if (manager && p.id) {
    if (p.status === 'pending') actions.push(['approve', '批准', 'btn'], ['reject', '驳回', 'btn secondary']);
    if (p.status === 'approved') actions.push(['activate', '确认开工', 'btn accent']);
    if (p.status === 'active') actions.push(['close', '关闭作业票', 'btn']);
  }

  el.innerHTML = `
    <div class="card">
      <div style="display:flex;gap:8px;margin-bottom:8px">${badge(PTW_STATUS, p.status)}<span class="badge info">${esc(PTW_TYPES[p.ptype] || p.ptype)}</span>${p.pending ? '<span class="badge warn">待同步</span>' : ''}</div>
      <h3>${esc(p.title)}</h3>
      <div class="kv"><span class="k">票号</span><span class="v">${esc(p.ptw_no || '同步后生成')}</span></div>
      <div class="kv"><span class="k">区域</span><span class="v">${esc(p.area || '-')}</span></div>
      <div class="kv"><span class="k">有效期</span><span class="v">${esc(fmt(p.valid_from))} ~ ${esc(fmt(p.valid_to))}</span></div>
      <div class="kv"><span class="k">申请人 / 监护人</span><span class="v">${esc(p.applicant || '-')} / ${esc(p.guardian || '-')}</span></div>
    </div>

    ${p.gas_test && Object.keys(p.gas_test).length ? `
      <div class="card">
        <h3>气体检测</h3>
        <div class="kv"><span class="k">氧含量</span><span class="v">${esc(p.gas_test.o2)} %</span></div>
        <div class="kv"><span class="k">可燃气体</span><span class="v">${esc(p.gas_test.lel)} %LEL</span></div>
        <div class="kv"><span class="k">硫化氢 / 一氧化碳</span><span class="v">${esc(p.gas_test.h2s)} / ${esc(p.gas_test.co)} ppm</span></div>
        <div class="kv"><span class="k">检测时间</span><span class="v">${esc(fmt(p.gas_test.at))}</span></div>
      </div>` : ''}

    <div class="card">
      <h3>安全措施</h3>
      ${(p.checklist || []).map((c) => `
        <div class="check-item">
          <input type="checkbox" ${c.checked ? 'checked' : ''} disabled />
          <div><div>${esc(c.item)}</div><div class="muted">${c.checked ? '已确认 ' + esc(c.by || '') : '未确认'}</div></div>
        </div>`).join('')}
    </div>

    ${(p.approvals || []).length ? `
      <div class="card">
        <h3>审批记录</h3>
        ${p.approvals.map((a) => `<div class="kv"><span class="k">${esc(a.role)} · ${esc(a.name)}</span><span class="v">${esc(fmt(a.at))}<br>${esc(a.comment || '')}</span></div>`).join('')}
      </div>` : ''}

    ${(p.signatures || []).length ? `
      <div class="section-title">签字记录</div>
      ${p.signatures.map((g) => `
        <div class="card">
          <div class="muted">${esc(g.role)} · ${esc(g.name)} · ${esc(g.at)}</div>
          <img class="sign-img" src="${esc(fileUrl(g.path))}" alt="签名" />
        </div>`).join('')}` : ''}

    ${actions.length ? `<div class="btn-row" style="flex-wrap:wrap">${actions.map(([a, t, cls]) => `<button class="${cls}" data-a="${a}" style="flex:1">${t}</button>`).join('')}</div>` : ''}
    <div class="btn-row" style="flex-wrap:wrap">
      ${canSign ? `<button class="btn ghost" style="flex:1" id="signBtn">现场签字（${esc(signRole)}）</button>` : ''}
      ${p.id ? `<button class="btn secondary" style="flex:1" id="pdfBtn">下载 PDF</button>` : ''}
    </div>
    ${p.id && !canSign && user.role !== 'worker' ? '<div class="muted" style="text-align:center;margin-top:8px">现场签字限作业负责人、监护人或班组长及以上</div>' : ''}
    <div class="muted" style="text-align:center;margin-top:8px">PDF 由服务端生成，票面格式固定，可直接归档或发送甲方</div>
  `;

  const signBtn = el.querySelector('#signBtn');
  if (signBtn) signBtn.addEventListener('click', async () => {
    const role = signRole;
    const img = await openSignPad({ title: `${role}签字`, role, name: user.name });
    if (!img) return;
    try {
      await api.permitSign(p.id, role, user.name, img);
      toast('已签字');
      await window.__sync();
      window.__render && window.__render();
    } catch (err) { toast(err.message); }
  });

  const pdfBtn = el.querySelector('#pdfBtn');
  if (pdfBtn) pdfBtn.addEventListener('click', () => downloadPdf(`/api/permits/${p.id}/pdf`, `${p.ptw_no || 'PTW'}.pdf`));

  el.querySelectorAll('[data-a]').forEach((b) => b.addEventListener('click', async () => {
    const action = b.dataset.a;
    let comment = '';
    let signature;
    if (action === 'reject') {
      comment = prompt('驳回原因') || '';
    } else if (action === 'approve') {
      const ok = confirm('批准需要签字确认，是否现在签字？');
      if (!ok) return;
      signature = await openSignPad({ title: '审批签字', role: '审批人', name: user.name });
      if (!signature) return;
    }
    try {
      await api.permitAction(p.id, action, comment, signature);
      toast('操作成功');
      await window.__sync();
      window.__render && window.__render();
    } catch (err) { toast(err.message); }
  }));
}

/* ---------------- 隐患 ---------------- */

export async function renderHazardList(el) {
  const hazards = await listOf('hazards');
  el.innerHTML = `
    <div style="margin-bottom:14px"><a class="btn accent" href="#/hazard/new">
      <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M3.4 8.4A2 2 0 0 1 5.4 6.4h1.9l1.3-2h6.8l1.3 2h1.9a2 2 0 0 1 2 2v8.4a2 2 0 0 1-2 2H5.4a2 2 0 0 1-2-2z"/>
        <circle cx="12" cy="12.6" r="3.3"/>
      </svg>拍照上报隐患</a></div>
    ${hazards.length ? hazards.map((h) => `
      <a class="list-item" href="#/hazard/view/${encodeURIComponent(h._key)}">
        <div class="main">
          <div class="title">${esc(h.description)}</div>
          <div class="sub">${esc(h.code || '待编号')} · ${esc(h.location)} · ${esc(fmt(h.created_at))}</div>
        </div>
        <div class="side">
          ${badge(HZ_SEVERITY, h.severity)}${badge(HZ_STATUS, h.status)}
        </div>
      </a>`).join('') : '<div class="empty">暂无隐患记录</div>'}
  `;
}

function compressImage(file, maxW = 1280, quality = 0.75) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const scale = Math.min(1, maxW / img.width);
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL('image/jpeg', quality));
      };
      img.onerror = reject;
      img.src = reader.result;
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

export function renderHazardNew(el) {
  el.innerHTML = `
    <form id="hzForm">
      <div class="card">
        <div class="field">
          <label>现场照片</label>
          <input type="file" accept="image/*" capture="environment" id="photoInput" />
          <img id="photoPreview" class="photo-preview" style="display:none" />
        </div>
        <div class="field"><label>隐患地点 *</label><input name="location" required placeholder="如：一车间 3# 线东侧" /></div>
        <div class="field"><label>隐患类别</label>
          <select name="category">${HZ_CATEGORY.map((c) => `<option>${esc(c)}</option>`).join('')}</select>
        </div>
        <div class="field"><label>严重程度</label>
          <div class="chips" id="sevChips">
            ${Object.entries(HZ_SEVERITY).map(([v, [t]], i) => `<button type="button" class="chip ${i === 0 ? 'active' : ''}" data-v="${v}">${t}</button>`).join('')}
          </div>
          <input type="hidden" name="severity" value="general" />
        </div>
        <div class="field"><label>问题描述 *</label><textarea name="description" required placeholder="写清楚位置、现象、可能后果"></textarea></div>
        <button type="button" class="btn ghost" id="geoBtn">获取当前定位</button>
        <div class="muted" id="geoText" style="margin-top:6px">未记录定位</div>
      </div>
      <div class="btn-row">
        <button class="btn secondary" type="button" onclick="location.hash='#/hazard'">取消</button>
        <button class="btn accent" type="submit">提交上报</button>
      </div>
    </form>
  `;

  let photo = '';
  let geo = {};
  el.querySelector('#photoInput').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    photo = await compressImage(file);
    const img = el.querySelector('#photoPreview');
    img.src = photo;
    img.style.display = '';
  });

  el.querySelector('#sevChips').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    el.querySelector('input[name=severity]').value = b.dataset.v;
    el.querySelectorAll('#sevChips .chip').forEach((c) => c.classList.toggle('active', c === b));
  });

  el.querySelector('#geoBtn').addEventListener('click', () => {
    if (!navigator.geolocation) return toast('设备不支持定位');
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        geo = { lat: +pos.coords.latitude.toFixed(6), lng: +pos.coords.longitude.toFixed(6), accuracy: Math.round(pos.coords.accuracy) };
        el.querySelector('#geoText').textContent = `已定位：${geo.lat}, ${geo.lng}（±${geo.accuracy}m）`;
      },
      () => toast('定位失败，可继续提交'),
      { enableHighAccuracy: true, timeout: 8000 }
    );
  });

  el.querySelector('#hzForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    const client_uuid = uuid();
    const payload = {
      client_uuid,
      location: f.location.value.trim(),
      category: f.category.value,
      description: f.description.value.trim(),
      severity: f.severity.value,
      geo,
      photo_base64: photo || undefined,
    };
    await put('hazards', {
      key: localKey(client_uuid), ...payload, code: '', status: 'reported',
      reporter: (getUser() || {}).name, created_at: new Date().toISOString(),
      photo_path: photo || '', pending: true,
    });
    await enqueue('hazard', payload);
    toast('已上报，联网后自动上传');
    location.hash = '#/hazard';
    window.__sync && window.__sync();
  });
}

export async function renderHazardDetail(el, key) {
  const h = await byKey('hazards', key);
  if (!h) { el.innerHTML = '<div class="empty">记录不存在</div>'; return; }
  const user = getUser() || {};
  const manager = ['supervisor', 'manager', 'admin'].includes(user.role);
  const img = h.photo_path || (h.photo_base64 || '');

  el.innerHTML = `
    ${img ? `<img class="photo-preview" src="${esc(fileUrl(img))}" alt="现场照片" />` : ''}
    <div class="card" style="margin-top:12px">
      <div style="display:flex;gap:8px;margin-bottom:8px">${badge(HZ_SEVERITY, h.severity)}${badge(HZ_STATUS, h.status)}${h.pending ? '<span class="badge warn">待同步</span>' : ''}</div>
      <h3>${esc(h.description)}</h3>
      <div class="kv"><span class="k">编号</span><span class="v">${esc(h.code || '同步后生成')}</span></div>
      <div class="kv"><span class="k">地点</span><span class="v">${esc(h.location)}</span></div>
      <div class="kv"><span class="k">类别</span><span class="v">${esc(h.category)}</span></div>
      <div class="kv"><span class="k">上报人</span><span class="v">${esc(h.reporter || '-')} · ${esc(fmt(h.created_at))}</span></div>
      <div class="kv"><span class="k">整改责任人</span><span class="v">${esc(h.assignee || '待指派')}</span></div>
      <div class="kv"><span class="k">整改期限</span><span class="v">${esc(h.due_date || '-')}</span></div>
      ${h.geo && h.geo.lat ? `<div class="kv"><span class="k">定位</span><span class="v">${esc(h.geo.lat)}, ${esc(h.geo.lng)}</span></div>` : ''}
    </div>

    ${h.rectify_note ? `<div class="card"><h3>整改说明</h3><div>${esc(h.rectify_note)}</div></div>` : ''}

    ${manager && h.id && h.status !== 'closed' ? `
      <div class="card">
        <h3>闭环处理</h3>
        <div class="field"><label>整改说明</label><textarea id="closeNote" placeholder="整改措施、完成情况"></textarea></div>
        <button class="btn" id="closeBtn">确认闭环</button>
      </div>` : ''}
  `;

  const btn = el.querySelector('#closeBtn');
  if (btn) btn.addEventListener('click', async () => {
    const note = el.querySelector('#closeNote').value.trim();
    if (!note) return toast('请填写整改说明');
    try {
      await api.hazardClose(h.id, note);
      toast('已闭环');
      await window.__sync();
      window.__render && window.__render();
    } catch (err) { toast(err.message); }
  });
}

/* ---------------- 我的 ---------------- */

export async function renderMe(el) {
  const user = getUser() || {};
  const certs = await listOf('certificates');

  el.innerHTML = `
    <section class="profile">
      <div class="profile-av">${esc((user.name || '?').slice(0, 1))}</div>
      <div class="profile-info">
        <div class="profile-name">${esc(user.name || '-')}</div>
        <div class="profile-sub">${esc(user.department || '未设置部门')} · ${esc({ admin: '管理员', manager: '车间主任', supervisor: '班组长', worker: '作业人员' }[user.role] || user.role)}</div>
      </div>
      <span class="profile-tag">${esc(user.username || '')}</span>
    </section>

    <div class="section-title">我的证书</div>
    ${certs.length ? certs.map((c) => {
      const d = dayLeft(c.expires_on);
      return `<div class="list-item">
        <div class="main">
          <div class="title">${esc(c.name)}</div>
          <div class="sub">${esc(c.cert_no || '')} · ${esc(c.issuer || '')}</div>
        </div>
        <span class="badge ${d < 0 ? 'danger' : d <= 30 ? 'warn' : 'ok'}">${d < 0 ? '已过期' : `剩 ${d} 天`}</span>
      </div>`;
    }).join('') : '<div class="empty">暂无证书记录（管理员可在后台录入）</div>'}
  `;

}

/* ---------------- 设置 ---------------- */

export async function renderSettings(el) {
  const user = getUser() || {};
  const queueCount = (await all('queue')).length;
  const lastSync = localStorage.getItem('safetyops.lastSync') || '从未同步';
  const roleCn = { admin: '管理员（安全总监）', manager: '车间主任', supervisor: '班组长', worker: '作业人员' }[user.role] || user.role;
  const canManage = ['supervisor', 'manager', 'admin'].includes(user.role);

  el.innerHTML = `
    <div class="card">
      <h3>当前账号</h3>
      <div class="kv"><span class="k">姓名</span><span class="v">${esc(user.name || '-')}</span></div>
      <div class="kv"><span class="k">账号</span><span class="v">${esc(user.username || '-')}</span></div>
      <div class="kv"><span class="k">角色</span><span class="v">${esc(roleCn)}</span></div>
      <div class="kv"><span class="k">部门</span><span class="v">${esc(user.department || '-')}</span></div>
    </div>

    <div class="section-title">账号安全</div>
    <form class="card" id="pwdForm">
      <div class="muted" style="margin-bottom:14px">定期换密码，尤其是第一次登录后。改完请用新密码重新登录。</div>
      <div class="field">
        <label>原密码</label>
        <input name="oldPassword" type="password" autocomplete="current-password" placeholder="当前登录密码" required />
      </div>
      <div class="field">
        <label>新密码</label>
        <input name="newPassword" type="password" autocomplete="new-password" placeholder="至少 6 位" minlength="6" required />
      </div>
      <div class="field">
        <label>确认新密码</label>
        <input name="confirmPassword" type="password" autocomplete="new-password" placeholder="再输一次" minlength="6" required />
      </div>
      <button class="btn secondary" type="submit">保存新密码</button>
    </form>

    ${canManage ? `
      <div class="section-title">人员与账号</div>
      <a class="list-item" href="#/people">
        <div class="main">
          <div class="title">人员管理</div>
          <div class="sub">新增账号、重置密码、停用、录入证书与培训</div>
        </div>
        <span class="badge info">进入</span>
      </a>` : ''}

    <div class="section-title">记录</div>
    <a class="list-item" href="#/audit">
      <div class="main">
        <div class="title">操作记录</div>
        <div class="sub">谁提交了作业票、谁签的字、证书谁改的，全员可查</div>
      </div>
      <span class="badge info">查看</span>
    </a>

    <div class="section-title">数据与同步</div>
    <div class="card">
      <div class="kv"><span class="k">网络</span><span class="v">${isOnline() ? '在线' : '离线'}</span></div>
      <div class="kv"><span class="k">最近同步</span><span class="v">${esc(fmt(lastSync))}</span></div>
      <div class="kv"><span class="k">待上传操作</span><span class="v">${queueCount} 条</span></div>
      <button class="btn secondary" id="syncNow" style="margin-top:12px">立即同步</button>
    </div>

    <div class="section-title">关于</div>
    <div class="card">
      <div class="kv"><span class="k">版本</span><span class="v">v0.7.0 · 开源版</span></div>
      <div class="kv"><span class="k">接口文档</span><span class="v"><a href="/docs" target="_blank">/docs</a></span></div>
      <div class="muted" style="margin-top:10px">离线数据保存在本机浏览器，清除浏览器数据会一并删除待同步记录。</div>
      <button class="btn ghost" id="logout" style="margin-top:14px;color:#d9453d;border-color:rgba(217,69,61,.25)">退出登录</button>
    </div>
  `;

  el.querySelector('#pwdForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const oldPwd = String(fd.get('oldPassword') || '');
    const newPwd = String(fd.get('newPassword') || '');
    const confirmPwd = String(fd.get('confirmPassword') || '');
    const btn = e.target.querySelector('button[type="submit"]');

    if (newPwd.length < 6) return toast('新密码至少 6 位');
    if (newPwd !== confirmPwd) return toast('两次输入的新密码不一致');
    if (newPwd === oldPwd) return toast('新密码不能和原密码相同');

    btn.disabled = true;
    btn.textContent = '保存中…';
    try {
      const res = await api.changePassword(oldPwd, newPwd);
      // 服务端换了口令指纹，旧 token 立即失效，这里立刻换上新的，避免用户被踢下线
      if (res && res.token) setSession(res.token, getUser() || {});
      e.target.reset();
      toast('密码已修改，其他设备上的登录已失效');
    } catch (err) {
      toast(err.message || '修改失败');
    } finally {
      btn.disabled = false;
      btn.textContent = '保存新密码';
    }
  });

  el.querySelector('#syncNow').addEventListener('click', () => window.__sync && window.__sync(true));
  el.querySelector('#logout').addEventListener('click', () => window.__logout && window.__logout());
}
/* ---------------- 手写签名 & PDF ---------------- */

function openInput({ title = '请输入', label = '', placeholder = '', type = 'text', hint = '' } = {}) {
  return new Promise((resolve) => {
    const wrap = document.createElement('div');
    wrap.className = 'modal';
    wrap.innerHTML = `
      <div class="modal-panel">
        <div class="modal-head">
          <strong>${esc(title)}</strong>
          <button class="modal-close" id="inputCancel" type="button" aria-label="关闭">×</button>
        </div>
        <form id="inputForm">
          <div class="field">
            <label>${esc(label)}</label>
            <input name="value" type="${type}" placeholder="${esc(placeholder)}" autocomplete="off" required />
          </div>
          ${hint ? `<div class="muted" style="margin-bottom:12px">${esc(hint)}</div>` : ''}
          <button class="btn" type="submit">确定</button>
        </form>
      </div>`;
    document.body.appendChild(wrap);
    const close = (val) => { wrap.remove(); resolve(val); };
    wrap.querySelector('#inputCancel').addEventListener('click', () => close(null));
    const input = wrap.querySelector('input');
    setTimeout(() => input.focus(), 30);
    wrap.querySelector('#inputForm').addEventListener('submit', (e) => {
      e.preventDefault();
      close(input.value.trim());
    });
  });
}

async function openSopHistory(sop) {
  let rows = [];
  try { rows = await api.sopVersions(sop.id); } catch (err) { toast(err.message || '取不到历史版本'); return; }
  const wrap = document.createElement('div');
  wrap.className = 'modal';
  wrap.innerHTML = `
    <div class="modal-panel">
      <div class="modal-head">
        <strong>${esc(sop.code)} 历史版本</strong>
        <button class="modal-close" id="hisClose" type="button" aria-label="关闭">×</button>
      </div>
      ${rows.length ? rows.map((r) => `
        <details class="list-item" style="display:block">
          <summary style="cursor:pointer">第 ${r.revision} 版 · ${esc(r.title || '-')}</summary>
          <div class="sub" style="color:var(--muted);font-size:12.5px">${esc(String(r.at || '').slice(0, 16).replace('T', ' '))} · 编辑人 ${esc(r.editor || '-')} · ${esc(r.version || '-')}</div>
          <div style="max-height:220px;overflow:auto;white-space:pre-wrap;font-size:13px;margin-top:8px">${esc(r.content || '')}</div>
        </details>`).join('') : '<div class="empty">还没有历史版本，第一次修改正文后才会有</div>'}
      <div class="muted" style="margin-top:10px">存的是每次被改动之前的内容，最多显示最近 50 版，点开可看全文。</div>
      <button class="btn" id="hisOk" type="button" style="margin-top:10px">关闭</button>
    </div>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.querySelector('#hisClose').addEventListener('click', close);
  wrap.querySelector('#hisOk').addEventListener('click', close);
}

function openSignPad({ title = '签字确认', role = '作业负责人', name = '' } = {}) {
  return new Promise((resolve) => {
    const wrap = document.createElement('div');
    wrap.className = 'modal';
    wrap.innerHTML = `
      <div class="modal-panel">
        <div class="modal-head">
          <strong>${esc(title)}</strong>
          <button class="modal-close" id="signCancel">×</button>
        </div>
        <div class="muted" style="margin-bottom:8px">${esc(role)}${name ? ' · ' + esc(name) : ''}　请用手指或鼠标在框内签名</div>
        <canvas id="signCanvas" class="sign-canvas"></canvas>
        <div class="btn-row">
          <button class="btn secondary" id="signClear" type="button">重签</button>
          <button class="btn" id="signOk" type="button">确认签字</button>
        </div>
      </div>`;
    document.body.appendChild(wrap);

    const canvas = wrap.querySelector('#signCanvas');
    const dpr = window.devicePixelRatio || 1;
    const w = Math.min(window.innerWidth - 64, 520);
    const h = 200;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    canvas.style.width = `${w}px`;
    canvas.style.height = `${h}px`;
    const ctx = canvas.getContext('2d');
    ctx.scale(dpr, dpr);
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, w, h);
    ctx.lineWidth = 3;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.strokeStyle = '#14283c';

    let drawing = false;
    let hasInk = false;
    let last = null;

    const point = (e) => {
      const r = canvas.getBoundingClientRect();
      const src = e.touches && e.touches.length ? e.touches[0] : e;
      return { x: src.clientX - r.left, y: src.clientY - r.top };
    };
    const start = (e) => { e.preventDefault(); drawing = true; last = point(e); };
    const move = (e) => {
      if (!drawing) return;
      e.preventDefault();
      const p = point(e);
      ctx.beginPath();
      ctx.moveTo(last.x, last.y);
      ctx.lineTo(p.x, p.y);
      ctx.stroke();
      last = p;
      hasInk = true;
    };
    const end = () => { drawing = false; };

    // 统一用 Pointer Events：手指、鼠标、手写笔（电磁笔/压感笔）都能画
    canvas.style.touchAction = 'none';
    canvas.addEventListener('pointerdown', (e) => {
      if (!e.isPrimary) return;
      e.preventDefault();
      if (canvas.setPointerCapture) {
        try { canvas.setPointerCapture(e.pointerId); } catch (_) { /* 老浏览器忽略 */ }
      }
      start(e);
    });
    canvas.addEventListener('pointermove', move);
    canvas.addEventListener('pointerup', end);
    canvas.addEventListener('pointercancel', end);

    const close = (value) => {
      wrap.remove();
      resolve(value);
    };

    wrap.querySelector('#signClear').addEventListener('click', () => {
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, w, h);
      hasInk = false;
    });
    wrap.querySelector('#signCancel').addEventListener('click', () => close(null));
    wrap.querySelector('#signOk').addEventListener('click', () => {
      if (!hasInk) { toast('请先签名'); return; }
      close(canvas.toDataURL('image/png'));
    });
  });
}

async function downloadPdf(path, filename) {
  try {
    const blob = await api.pdf(path);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    toast('PDF 已下载');
  } catch (err) {
    toast(err.message || '导出失败');
  }
}

/* ---------------- 人员管理（管理员 / 车间主任） ---------------- */

const ROLE_CN = { admin: '管理员', manager: '车间主任', supervisor: '班组长', worker: '作业人员' };

function isManager(user) {
  return ['supervisor', 'manager', 'admin'].includes((user || {}).role);
}

export async function renderPeople(el) {
  const user = getUser() || {};
  if (!isManager(user)) {
    el.innerHTML = '<div class="empty">只有班组长及以上角色可以管理人员</div>';
    return;
  }
  let data;
  try {
    data = await api.users();
  } catch (err) {
    el.innerHTML = `<div class="empty">${esc(err.message || '加载失败')}<br>人员管理需要联网</div>`;
    return;
  }
  const roles = [['', '全部'], ['worker', '作业人员'], ['supervisor', '班组长'], ['manager', '车间主任'], ['admin', '管理员']];
  el.innerHTML = `
    <div class="card" style="display:flex;justify-content:space-between;align-items:center">
      <div>
        <div style="font-weight:600">在册 ${data.items.filter((u) => u.active).length} 人</div>
        <div class="muted">停用 ${data.items.filter((u) => !u.active).length} 人</div>
      </div>
      <a class="btn" style="width:auto;padding:8px 14px" href="#/people/new">+ 新增人员</a>
    </div>
    <div class="chips" id="roleChips">
      ${roles.map(([v, t], i) => `<button class="chip ${i === 0 ? 'active' : ''}" data-r="${v}">${t}</button>`).join('')}
    </div>
    <div class="field"><input id="peopleSearch" placeholder="搜索姓名、账号或部门" /></div>
    <div id="peopleList"></div>
  `;

  let role = '';
  let kw = '';
  const draw = () => {
    const rows = data.items.filter((u) => (!role || u.role === role)
      && (!kw || `${u.name}${u.username}${u.department || ''}`.toLowerCase().includes(kw.toLowerCase())));
    el.querySelector('#peopleList').innerHTML = rows.length ? rows.map((u) => `
      <a class="list-item" href="#/people/view/${u.id}">
        <div class="main">
          <div class="title">${esc(u.name)}${u.active ? '' : ' <span class="badge">已停用</span>'}</div>
          <div class="sub">${esc(u.username)} · ${esc(u.department || '未填部门')} · 证书 ${u.cert_count} 本</div>
        </div>
        <span class="badge info">${esc(ROLE_CN[u.role] || u.role)}</span>
      </a>`).join('') : '<div class="empty">没有匹配的人员</div>';
  };
  draw();
  el.querySelector('#peopleSearch').addEventListener('input', (e) => { kw = e.target.value.trim(); draw(); });
  el.querySelector('#roleChips').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    role = b.dataset.r;
    el.querySelectorAll('#roleChips .chip').forEach((c) => c.classList.toggle('active', c === b));
    draw();
  });
}

export async function renderPersonDetail(el, id) {
  const user = getUser() || {};
  if (!isManager(user)) { el.innerHTML = '<div class="empty">无权限</div>'; return; }

  let person;
  let certs = [];
  try {
    person = (await api.users()).items.find((u) => String(u.id) === String(id));
    certs = (await api.certificates()).items.filter((c) => String(c.user_id) === String(id));
  } catch (err) {
    el.innerHTML = `<div class="empty">${esc(err.message || '加载失败')}</div>`;
    return;
  }
  if (!person) { el.innerHTML = '<div class="empty">人员不存在</div>'; return; }

  certs.sort((a, b) => dayLeft(a.expires_on) - dayLeft(b.expires_on));
  const expired = certs.filter((c) => dayLeft(c.expires_on) < 0).length;
  const soon = certs.filter((c) => { const d = dayLeft(c.expires_on); return d >= 0 && d <= 60; }).length;
  const good = certs.length - expired - soon;

  el.innerHTML = `
    <div class="card person-head">
      <div class="person-av">${esc((person.name || '?').slice(0, 1))}</div>
      <div class="person-info">
        <div class="person-name">${esc(person.name)}</div>
        <div class="person-sub">${esc(ROLE_CN[person.role] || person.role)} · ${esc(person.department || '未填部门')}</div>
      </div>
      <button class="person-edit" id="editProfile">编辑</button>
    </div>

    <div class="card">
      <div class="kv"><span class="k">账号</span><span class="v">${esc(person.username)}</span></div>
      <div class="kv"><span class="k">状态</span><span class="v">${person.active ? '在册可用' : '已停用'}</span></div>
      <div class="kv"><span class="k">部门</span><span class="v">${esc(person.department || '—')}</span></div>
      <div class="kv"><span class="k">电话</span><span class="v">${esc(person.phone || '—')}</span></div>
      <div class="kv"><span class="k">持证</span><span class="v">${certs.length} 本</span></div>
    </div>

    <div class="section-title">证书台账${certs.length ? ` · 有效 ${good} / 临期 ${soon} / 过期 ${expired}` : ''}</div>
    ${certs.length ? certs.map((c) => {
      const d = dayLeft(c.expires_on);
      const cls = d < 0 ? 'danger' : d <= 60 ? 'warn' : 'ok';
      const label = d < 0 ? `已过期 ${-d} 天` : d <= 60 ? `${d} 天后到期` : `剩 ${d} 天`;
      // 有效期进度：以 3 年为一个参考周期，越靠后条越短
      const total = Math.max(365 * 3, d + 30);
      const pct = Math.max(4, Math.min(100, Math.round((d / total) * 100)));
      return `<div class="list-item cert-row" data-cert="${c.id}" style="align-items:flex-start;cursor:pointer">
        <div class="main" style="min-width:0">
          <div class="title">${esc(c.name)}</div>
          <div class="sub">${esc(c.cert_no || '无编号')} · 到期 ${esc(c.expires_on)}</div>
          <div class="cert-bar"><i class="${cls}" style="width:${pct}%"></i></div>
        </div>
        <div style="display:flex;flex-direction:column;align-items:flex-end;gap:6px">
          <span class="badge ${cls}">${label}</span>
          <span class="muted" style="font-size:12px">编辑 ›</span>
        </div>
      </div>`;
    }).join('') : '<div class="empty">还没有证书，点下面「录入证书」添加</div>'}

    <div class="btn-row">
      <button class="btn" id="addCert">+ 录入证书</button>
      <button class="btn secondary" id="addTraining">+ 培训记录</button>
    </div>
    <div class="btn-row">
      <button class="btn ghost" id="resetPwd">重置密码</button>
      <button class="btn ${person.active ? 'danger' : 'secondary'}" id="toggleActive">${person.active ? '停用账号' : '恢复账号'}</button>
    </div>
    <div class="muted" style="text-align:center;margin-top:8px">修改资料、证书续期需要联网保存</div>
  `;

  el.querySelector('#editProfile').addEventListener('click', () => { location.hash = `#/people/${person.id}/edit`; });
  el.querySelectorAll('[data-cert]').forEach((row) => row.addEventListener('click', () => {
    location.hash = `#/people/${person.id}/certedit/${row.dataset.cert}`;
  }));

  el.querySelector('#addCert').addEventListener('click', () => { location.hash = `#/people/${person.id}/cert`; });

  el.querySelector('#addTraining').addEventListener('click', async () => {
    const course = prompt('培训课程名称，例如：动火作业安全');
    if (!course) return;
    const hours = Number(prompt('培训学时', '4') || 0);
    try {
      await api.addTraining(person.id, { course, hours, trained_on: new Date().toISOString().slice(0, 10) });
      toast('培训记录已添加');
    } catch (err) { toast(err.message); }
  });

  el.querySelector('#resetPwd').addEventListener('click', async () => {
    const pwd = await openInput({
      title: '重置密码',
      label: `为 ${person.name} 设置新密码`,
      placeholder: '至少 6 位',
      type: 'password',
      hint: '重置后请当面告知本人，让对方登录后到「设置 → 账号安全」改掉。',
    });
    if (!pwd) return;
    if (pwd.length < 6) { toast('密码至少 6 位'); return; }
    try {
      await api.resetPassword(person.id, pwd);
      toast('密码已重置');
    } catch (err) { toast(err.message); }
  });

  el.querySelector('#toggleActive').addEventListener('click', async () => {
    if (person.active && !confirm(`停用后 ${person.name} 将无法登录，确认？`)) return;
    try {
      await api.updateUser(person.id, { active: !person.active });
      toast(person.active ? '已停用' : '已恢复');
      await window.__sync();
      window.__render && window.__render();
    } catch (err) { toast(err.message); }
  });
}

export async function renderPersonEdit(el, id) {
  const user = getUser() || {};
  if (!isManager(user)) { el.innerHTML = '<div class="empty">无权限</div>'; return; }
  let person;
  try {
    person = (await api.users()).items.find((u) => String(u.id) === String(id));
  } catch (err) {
    el.innerHTML = `<div class="empty">${esc(err.message || '加载失败')}</div>`;
    return;
  }
  if (!person) { el.innerHTML = '<div class="empty">人员不存在</div>'; return; }
  const canGrantManage = user.role === 'admin';

  el.innerHTML = `
    <form id="editForm">
      <div class="card">
        <div class="muted" style="margin-bottom:10px">账号 ${esc(person.username)} 不可修改；改密码请用详情页「重置密码」。</div>
        <div class="field"><label>姓名 *</label><input name="name" value="${esc(person.name)}" /></div>
        <div class="field"><label>部门</label><input name="department" value="${esc(person.department || '')}" placeholder="如：生产部" /></div>
        <div class="field"><label>电话</label><input name="phone" value="${esc(person.phone || '')}" placeholder="11 位手机号" /></div>
        <div class="field"><label>角色 *</label>
          <select name="role">
            ${Object.entries(ROLE_CN).map(([k, v]) => {
              const dis = (k === 'manager' || k === 'admin') && !canGrantManage ? ' disabled' : '';
              return `<option value="${k}"${k === person.role ? ' selected' : ''}${dis}>${v}</option>`;
            }).join('')}
          </select>
        </div>
        ${!canGrantManage ? '<div class="muted">车间主任只能设置班组长和作业人员，管理类角色需安全总监操作。</div>' : ''}
      </div>
      <div class="btn-row">
        <button class="btn secondary" type="button" id="cancelBtn">取消</button>
        <button class="btn" type="submit" id="saveBtn">保存修改</button>
      </div>
    </form>
  `;

  el.querySelector('#cancelBtn').addEventListener('click', () => { location.hash = `#/people/view/${person.id}`; });
  el.querySelector('#editForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    const name = f.name.value.trim();
    const phone = f.phone.value.trim();
    if (!name) { toast('姓名不能为空'); return; }
    if (phone && !/^1\d{10}$/.test(phone)) { toast('电话请填 11 位手机号'); return; }
    const body = { name, department: f.department.value.trim(), phone, role: f.role.value };
    try {
      await api.updateUser(person.id, body);
      toast('资料已保存');
      await window.__sync();
      location.hash = `#/people/view/${person.id}`;
    } catch (err) { toast(err.message); }
  });
}

export async function renderPersonCertEdit(el, uid, cid) {
  const user = getUser() || {};
  if (!isManager(user)) { el.innerHTML = '<div class="empty">无权限</div>'; return; }
  let cert;
  try {
    cert = (await api.certificates()).items.find((c) => String(c.id) === String(cid));
  } catch (err) {
    el.innerHTML = `<div class="empty">${esc(err.message || '加载失败')}</div>`;
    return;
  }
  if (!cert) { el.innerHTML = '<div class="empty">证书不存在</div>'; return; }
  const d = dayLeft(cert.expires_on);
  const cls = d < 0 ? 'danger' : d <= 60 ? 'warn' : 'ok';

  el.innerHTML = `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
        <strong>${esc(cert.name)}</strong>
        <span class="badge ${cls}">${d < 0 ? `已过期 ${-d} 天` : `剩 ${d} 天`}</span>
      </div>
      <div class="kv"><span class="k">持证人</span><span class="v">${esc(cert.holder || '')}</span></div>
      <div class="kv"><span class="k">当前到期</span><span class="v">${esc(cert.expires_on)}</span></div>
    </div>

    <div class="section-title">快捷续期</div>
    <div class="card">
      <div class="field">
        <label>从哪天开始算</label>
        <input id="renewFrom" type="date" value="${esc(cert.expires_on || '')}" />
      </div>
      <div class="renew-quick">
        ${[1, 2, 3, 5].map((y) => `<button class="chip" data-renew="${y}">+${y} 年</button>`).join('')}
      </div>
      <input id="renewYears" type="number" min="1" max="20" step="1" value="3" style="margin-top:10px" placeholder="自定义年限" />
      <div class="renew-preview" id="renewPreview"></div>
      <button class="btn accent" id="doRenew" style="margin-top:10px">按以上设置续期</button>
      <div class="muted" style="margin-top:10px">默认从当前到期日开始顺延；换证后从新证发证日算起，就把起始日改成发证日。</div>
    </div>

    <form id="certForm">
      <div class="section-title">修改证书信息</div>
      <div class="card">
        <div class="field"><label>证书名称 *</label><input name="name" value="${esc(cert.name)}" /></div>
        <div class="field"><label>证书编号</label><input name="cert_no" value="${esc(cert.cert_no || '')}" /></div>
        <div class="field"><label>发证机关</label><input name="issuer" value="${esc(cert.issuer || '')}" /></div>
        <div class="field"><label>发证日期</label><input name="issued_on" type="date" value="${esc(cert.issued_on || '')}" /></div>
        <div class="field"><label>到期日期 *</label><input name="expires_on" type="date" value="${esc(cert.expires_on || '')}" /></div>
      </div>
      <div class="btn-row">
        <button class="btn secondary" type="button" id="cancelBtn">取消</button>
        <button class="btn" type="submit">保存</button>
      </div>
    </form>

    <div class="btn-row">
      <button class="btn danger" id="delCert">删除这本证书</button>
    </div>
  `;

  el.querySelector('#cancelBtn').addEventListener('click', () => { location.hash = `#/people/view/${uid}`; });

  const fromEl = el.querySelector('#renewFrom');
  const yearsEl = el.querySelector('#renewYears');
  const preview = el.querySelector('#renewPreview');

  function addYears(dateStr, years) {
    if (!dateStr || !years) return '';
    const d = new Date(dateStr + 'T00:00:00');
    if (Number.isNaN(d.getTime())) return '';
    const y = d.getFullYear() + Number(years);
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    const last = new Date(y, d.getMonth() + 1, 0).getDate();
    return `${y}-${m}-${String(Math.min(Number(day), last)).padStart(2, '0')}`;
  }

  function refreshPreview() {
    const base = fromEl.value;
    const years = Number(yearsEl.value);
    const target = addYears(base, years);
    el.querySelectorAll('[data-renew]').forEach((b) => {
      b.classList.toggle('active', Number(b.dataset.renew) === years);
    });
    if (!base) { preview.textContent = '先选一个起始日期'; return; }
    if (!years || years < 1) { preview.textContent = '年限至少 1 年'; return; }
    preview.textContent = `${base} + ${years} 年 → ${target} 到期`;
  }

  el.querySelectorAll('[data-renew]').forEach((b) => b.addEventListener('click', () => {
    yearsEl.value = b.dataset.renew;
    refreshPreview();
  }));
  fromEl.addEventListener('change', refreshPreview);
  yearsEl.addEventListener('input', refreshPreview);
  refreshPreview();

  el.querySelector('#doRenew').addEventListener('click', async () => {
    const base = fromEl.value;
    const years = Number(yearsEl.value);
    if (!base) { toast('请选择续期起始日期'); return; }
    if (!years || years < 1 || years > 20) { toast('续期年限需在 1–20 年之间'); return; }
    const target = addYears(base, years);
    if (!confirm(`从 ${base} 起算 ${years} 年，到期日将改为 ${target}，确认？`)) return;
    try {
      await api.updateCertificate(uid, cid, { renew_years: years, renew_from: base });
      toast(`已续期至 ${target}`);
      await window.__sync();
      location.hash = `#/people/view/${uid}`;
    } catch (err) { toast(err.message); }
  });

  el.querySelector('#certForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    const name = f.name.value.trim();
    const expires = f.expires_on.value;
    if (!name) { toast('证书名称不能为空'); return; }
    if (!expires) { toast('请填写到期日期'); return; }
    try {
      await api.updateCertificate(uid, cid, {
        name,
        cert_no: f.cert_no.value.trim(),
        issuer: f.issuer.value.trim(),
        issued_on: f.issued_on.value || null,
        expires_on: expires,
      });
      toast('证书已更新');
      await window.__sync();
      location.hash = `#/people/view/${uid}`;
    } catch (err) { toast(err.message); }
  });

  el.querySelector('#delCert').addEventListener('click', async () => {
    if (!confirm(`删除「${cert.name}」后不影响历史记录，但台账不再提醒，确认？`)) return;
    try {
      await api.deleteCertificate(uid, cid);
      toast('证书已删除');
      await window.__sync();
      location.hash = `#/people/view/${uid}`;
    } catch (err) { toast(err.message); }
  });
}

export function renderPersonNew(el) {
  const user = getUser() || {};
  if (!isManager(user)) { el.innerHTML = '<div class="empty">无权限</div>'; return; }
  const roleOptions = user.role === 'admin'
    ? [['worker', '作业人员'], ['supervisor', '班组长'], ['manager', '车间主任'], ['admin', '管理员']]
    : [['worker', '作业人员'], ['supervisor', '班组长']];

  el.innerHTML = `
    <form id="personForm">
      <div class="card">
        <div class="field"><label>姓名 *</label><input name="name" placeholder="如：李强" /></div>
        <div class="field"><label>登录账号 *</label><input name="username" autocomplete="off" placeholder="拼音或工号，如 liqiang" /></div>
        <div class="field"><label>初始密码 *</label><input name="password" type="text" placeholder="至少 6 位，交给本人后让其自行修改" /></div>
        <div class="field"><label>角色</label>
          <select name="role">${roleOptions.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select>
        </div>
        <div class="field"><label>部门</label><input name="department" placeholder="如：一车间" /></div>
        <div class="field"><label>手机号</label><input name="phone" placeholder="选填，11 位手机号" /></div>
      </div>
      <div class="btn-row">
        <button class="btn secondary" type="button" id="cancelBtn">取消</button>
        <button class="btn" type="submit">创建账号</button>
      </div>
      <div class="muted" style="text-align:center;margin-top:8px">创建后本人用账号密码登录，可自行查看 SOP、开作业票、拍照上报隐患</div>
    </form>
  `;

  el.querySelector('#cancelBtn').addEventListener('click', () => { location.hash = '#/people'; });

  el.querySelector('#personForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    const name = f.name.value.trim();
    const username = f.username.value.trim();
    const password = f.password.value;
    const phone = f.phone.value.trim();
    if (!name) { toast('姓名不能为空'); return; }
    if (!username) { toast('登录账号不能为空'); return; }
    if (!/^[A-Za-z0-9_.-]{3,32}$/.test(username)) { toast('账号用字母、数字、下划线，3–32 位'); return; }
    if (!password || password.length < 6) { toast('初始密码至少 6 位'); return; }
    if (phone && !/^1\d{10}$/.test(phone)) { toast('手机号请填 11 位'); return; }
    try {
      await api.createUser({
        name, username, password,
        role: f.role.value,
        department: f.department.value.trim(),
        phone,
      });
      toast('账号已创建，可直接登录');
      await window.__sync(true);
      location.hash = '#/people';
    } catch (err) { toast(err.message); }
  });
}

export function renderPersonCertNew(el, id) {
  el.innerHTML = `
    <form id="certForm">
      <div class="card">
        <div class="field"><label>证书名称 *</label><input name="name" required placeholder="如：低压电工作业操作证" /></div>
        <div class="field"><label>证书编号</label><input name="cert_no" placeholder="如 T120101..." /></div>
        <div class="field"><label>发证机关</label><input name="issuer" placeholder="如：天津市应急管理局" /></div>
        <div class="field"><label>发证日期</label><input name="issued_on" type="date" /></div>
        <div class="field"><label>到期日期 *</label><input name="expires_on" type="date" required /></div>
        <div class="muted">到期前 60 天会在首页和“我的”里提醒，30 天内标黄。</div>
      </div>
      <div class="btn-row">
        <button class="btn secondary" type="button" onclick="history.back()">取消</button>
        <button class="btn" type="submit">保存证书</button>
      </div>
    </form>
  `;

  el.querySelector('#certForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      await api.addCertificate(id, {
        name: f.name.value.trim(),
        cert_no: f.cert_no.value.trim(),
        issuer: f.issuer.value.trim(),
        issued_on: f.issued_on.value || null,
        expires_on: f.expires_on.value,
      });
      toast('证书已录入');
      await window.__sync();
      location.hash = `#/people/view/${id}`;
    } catch (err) { toast(err.message); }
  });
}

const AUDIT_ACTION = {
  create: ['新建', 'ok'], update: ['修改', 'info'], delete: ['删除', 'danger'],
  sign: ['签字', 'warn'], approve: ['批准', 'ok'], reject: ['驳回', 'danger'],
  login: ['登录', 'info'], reset_password: ['重置密码', 'warn'], close: ['关闭', 'info'],
  activate: ['开工', 'ok'], closed: ['整改完成', 'ok'], rectified: ['已整改', 'ok'],
  submit: ['提交', 'info'], renew: ['续期', 'ok'],
};

function auditPayloadText(p) {
  if (!p || typeof p !== 'object') return '';
  const keys = Object.keys(p);
  if (!keys.length) return '';
  const parts = keys.slice(0, 3).map((k) => {
    let v = p[k];
    if (v && typeof v === 'object') v = JSON.stringify(v);
    const vv = String(v);
    return `${k}=${vv.length > 20 ? vv.slice(0, 20) + '…' : vv}`;
  });
  return parts.join(' · ');
}

export async function renderAudit(el) {
  const filters = [['', '全部'], ['permit', '作业票'], ['jsa', 'JSA'], ['hazard', '隐患'],
    ['user', '人员'], ['certificate', '证书'], ['training', '培训']];
  const seg = location.hash.replace(/^#\//, '').split('/').filter(Boolean);
  const current = seg[1] || '';

  let data;
  try {
    data = await api.audit(current ? `?entity=${encodeURIComponent(current)}&limit=200` : '?limit=200');
  } catch (err) {
    el.innerHTML = `<div class="empty">${esc(err.message || '加载失败')}</div>`;
    return;
  }
  const items = data.items || [];

  el.innerHTML = `
    <div class="chips">
      ${filters.map(([v, t]) => `<button class="chip${v === current ? ' active' : ''}" data-f="${v}">${t}</button>`).join('')}
    </div>
    <div class="muted" style="margin:2px 0 10px">共 ${items.length} 条，按时间倒序，仅展示最近 200 条</div>
    ${items.length ? items.map((it) => {
      const [cn, cls] = AUDIT_ACTION[it.action] || [it.action, ''];
      const detail = auditPayloadText(it.payload);
      return `<div class="list-item" style="align-items:flex-start">
        <div class="main" style="min-width:0">
          <div class="title" style="font-size:15px">${esc(it.actor || '系统')} · ${esc(cn)}${esc(it.entity_cn)}${it.entity_id ? ' #' + it.entity_id : ''}</div>
          <div class="sub">${esc(fmt(it.at))}${detail ? ' · ' + esc(detail) : ''}</div>
        </div>
        <span class="badge ${cls}">${esc(cn)}</span>
      </div>`;
    }).join('') : '<div class="empty">还没有操作记录</div>'}
  `;

  el.querySelectorAll('[data-f]').forEach((b) => b.addEventListener('click', () => {
    const v = b.dataset.f;
    location.hash = v ? `#/audit/${v}` : '#/audit';
  }));
}
