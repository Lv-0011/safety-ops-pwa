// 只封装网络请求；页面渲染一律读 IndexedDB，所以断网不影响浏览
const TOKEN_KEY = 'safetyops.token';
const USER_KEY = 'safetyops.user';
const BASE = '';

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || '';
}

export function getUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
  } catch {
    return null;
  }
}

export function setSession(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export function isOnline() {
  return navigator.onLine;
}

async function request(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(BASE + path, { ...options, headers });
  if (res.status === 401) {
    clearSession();
    throw new Error('登录已过期，请重新登录');
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) throw new Error((data && data.detail) || `请求失败 ${res.status}`);
  return data;
}

export const api = {
  login: (username, password) =>
    request('/api/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) }),
  pull: (since) => request(`/api/sync/pull${since ? `?since=${encodeURIComponent(since)}` : ''}`),
  push: (ops) => request('/api/sync/push', { method: 'POST', body: JSON.stringify({ ops }) }),
  dashboard: () => request('/api/dashboard'),
  me: () => request('/api/auth/me'),
  changePassword: (oldPassword, newPassword) =>
    request('/api/auth/password', {
      method: 'POST',
      body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
    }),
  jsaApprove: (id, approved, comment) =>
    request(`/api/jsa/${id}/approve`, { method: 'POST', body: JSON.stringify({ approved, comment }) }),
  permitAction: (id, action, comment, signature_base64) =>
    request(`/api/permits/${id}/action`, {
      method: 'POST',
      body: JSON.stringify({ action, comment, signature_base64: signature_base64 || null }),
    }),
  permitSign: (id, role, name, image_base64) =>
    request(`/api/permits/${id}/sign`, { method: 'POST', body: JSON.stringify({ role, name, image_base64 }) }),
  jsaSign: (id, role, name, image_base64) =>
    request(`/api/jsa/${id}/sign`, { method: 'POST', body: JSON.stringify({ role, name, image_base64 }) }),
  pdf: async (path) => {
    const res = await fetch(path, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error('PDF 导出失败');
    return res.blob();
  },
  sopVersions: (id) => request(`/api/sops/${id}/versions`),
  users: () => request('/api/users'),
  createUser: (body) => request('/api/users', { method: 'POST', body: JSON.stringify(body) }),
  updateUser: (id, body) => request(`/api/users/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  resetPassword: (id, password) =>
    request(`/api/users/${id}/reset-password`, { method: 'POST', body: JSON.stringify({ password }) }),
  addCertificate: (id, body) =>
    request(`/api/users/${id}/certificates`, { method: 'POST', body: JSON.stringify(body) }),
  addTraining: (id, body) =>
    request(`/api/users/${id}/training`, { method: 'POST', body: JSON.stringify(body) }),
  updateCertificate: (uid, cid, body) =>
    request(`/api/users/${uid}/certificates/${cid}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteCertificate: (uid, cid) =>
    request(`/api/users/${uid}/certificates/${cid}`, { method: 'DELETE' }),
  audit: (params = '') => request(`/api/audit${params}`),
  sop: (id) => request(`/api/sops/${id}`),
  createSop: (body) => request('/api/sops', { method: 'POST', body: JSON.stringify(body) }),
  updateSop: (id, body) => request(`/api/sops/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  uploadSopImage: (image_base64) =>
    request('/api/sops/upload-image', { method: 'POST', body: JSON.stringify({ image_base64 }) }),
  certificates: () => request('/api/training/certificates'),
  hazardClose: (id, note, status = 'closed') =>
    request(`/api/hazards/${id}/close`, { method: 'POST', body: JSON.stringify({ rectify_note: note, status }) }),
};