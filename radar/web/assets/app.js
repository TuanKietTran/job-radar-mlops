// radar/web/assets/app.js
// Shared frontend shell for Project Radar.
// Exports: api, h, mount, table, badge, fmtDate, fmtMoney, fmtRelative, shortId, setActions, toast, poll.
const NAV_GROUPS = [
  { label: 'Pipeline', items: [
    { key: 'overview', label: 'Overview', href: 'index.html' },
    { key: 'opportunities', label: 'Opportunities', href: 'opportunities.html' },
    { key: 'proposals', label: 'Proposals', href: 'proposals.html' },
    { key: 'submissions', label: 'Submissions', href: 'submissions.html' },
  ] },
  { label: 'Agents', items: [
    { key: 'agents', label: 'Agents', href: 'agents.html' },
    { key: 'agent', label: 'Agent', href: 'agent.html', icon: 'agents' },
    { key: 'hierarchy', label: 'Hierarchy', href: 'hierarchy.html' },
    { key: 'tasks', label: 'Tasks and Workflows', href: 'tasks.html' },
  ] },
  { label: 'Setup', items: [
    { key: 'profile', label: 'Profile', href: 'profile.html' },
    { key: 'sources', label: 'Sources', href: 'sources.html' },
    { key: 'credentials', label: 'Credentials', href: 'credentials.html' },
    { key: 'policies', label: 'Policies', href: 'policies.html' },
    { key: 'gateway', label: 'Model Gateway', href: 'gateway.html' },
  ] },
  { label: 'Insight', items: [
    { key: 'analytics', label: 'Analytics', href: 'analytics.html' },
    { key: 'mlops', label: 'MLOps', href: 'mlops.html' },
  ] },
];
const SETTINGS_ITEM = { key: 'settings', label: 'Settings', href: 'settings.html' };
let actionsEl = null;
let pendingActions = null;
let countEls = {};
export async function api(path, options = {}) {
  const method = options.method || 'GET';
  const body = options.body;
  const res = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  let data = null;
  const text = await res.text();
  if (text) { try { data = JSON.parse(text); } catch (e) { data = text; } }
  if (!res.ok) { const msg = (data && data.detail) || (data && data.message) || (typeof data === 'string' && data) || ('Request failed: ' + res.status); throw new Error(msg); }
  return data;
}
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class' || k === 'className') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k === 'style') el.setAttribute('style', v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === 'dataset' && typeof v === 'object') Object.assign(el.dataset, v);
      else if (k === 'text') el.textContent = v;
      else if (k === 'html') el.innerHTML = v;
      else el.setAttribute(k, v);
    }
  }
  const add = (child) => {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) { child.forEach(add); return; }
    if (child instanceof Node) el.appendChild(child);
    else el.appendChild(document.createTextNode(String(child)));
  };
  children.forEach(add);
  return el;
}
function countRunning(data) {
  if (typeof data === 'number') return data;
  if (!data || typeof data !== 'object') return 0;
  if (typeof data.running === 'number') return data.running;
  if (typeof data.running_tasks === 'number') return data.running_tasks;
  const list = Array.isArray(data) ? data : (data.agents || data.tasks || data.items || null);
  if (Array.isArray(list)) return list.filter((x) => x && (x.status === 'running' || x.state === 'running')).length;
  if (typeof data.count === 'number') return data.count;
  return 0;
}
function countItems(data) {
  if (Array.isArray(data)) return data.length;
  if (!data || typeof data !== 'object') return 0;
  if (Array.isArray(data.items)) return data.items.length;
  if (Array.isArray(data.tasks)) return data.tasks.length;
  if (typeof data.total === 'number') return data.total;
  if (typeof data.count === 'number') return data.count;
  return 0;
}
function setCount(key, n) {
  const slot = countEls[key];
  if (!slot) return;
  if (n > 0) { slot.dot.style.display = ''; slot.count.textContent = String(n); slot.count.style.display = ''; }
  else { slot.dot.style.display = 'none'; slot.count.textContent = ''; slot.count.style.display = 'none'; }
}
async function updateLiveCounts() {
  const showUnknown = (key) => { const slot = countEls[key]; if (!slot) return; slot.dot.style.display = 'none'; slot.count.textContent = '?'; slot.count.style.display = ''; slot.count.title = 'Live count unavailable'; };
  try { const runtime = await api('/api/agents/runtime'); setCount('agents', countRunning(runtime)); } catch (e) { showUnknown('agents'); }
  try { const waiting = await api('/api/tasks?status=waiting_human'); setCount('tasks', countItems(waiting)); } catch (e) { showUnknown('tasks'); }
}
const AGENT_SESSION_KEY = 'radar-agent-session-id';
function installAgentDrawer(activeKey) {
  if (activeKey === 'agent' || document.getElementById('askAgentBtn')) return;
  let sessionId = null;
  let loaded = false;
  let busy = false;
  const log = h('div', { style: { flex: '1', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '8px', padding: '14px' } });
  const input = h('textarea', { rows: '2', placeholder: 'Ask the agent...' });
  input.style.flex = '1';
  const sendBtn = h('button', { class: 'btn btn-sm', onclick: function () { send(); } }, 'Send');
  const panel = h('div', { id: 'askAgentPanel', style: { position: 'fixed', right: '20px', bottom: '76px', width: 'min(380px, calc(100vw - 32px))', height: 'min(560px, calc(100vh - 110px))', display: 'none', flexDirection: 'column', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', boxShadow: '0 12px 32px rgba(0,0,0,0.25)', zIndex: '60', overflow: 'hidden' } });
  const closeBtn = h('button', { class: 'btn btn-sm btn-outline', onclick: function () { panel.style.display = 'none'; } }, 'Close');
  const header = h('div', { style: { display: 'flex', alignItems: 'center', gap: '8px', padding: '12px 14px', borderBottom: '1px solid var(--border)' } }, h('span', { style: { fontWeight: '600', flex: '1' } }, 'Ask agent'), h('a', { href: 'agent.html', style: { fontSize: '13px' } }, 'Full page'), closeBtn);
  const footer = h('div', { style: { display: 'flex', gap: '8px', alignItems: 'flex-end', padding: '12px 14px', borderTop: '1px solid var(--border)' } }, input, sendBtn);
  panel.appendChild(header);
  panel.appendChild(log);
  panel.appendChild(footer);
  const toggle = h('button', { id: 'askAgentBtn', class: 'btn', style: { position: 'fixed', right: '20px', bottom: '20px', zIndex: '60', height: '40px', borderRadius: '999px', boxShadow: '0 8px 24px rgba(0,0,0,0.25)' }, onclick: function () { togglePanel(); } }, 'Ask agent');
  document.body.appendChild(panel);
  document.body.appendChild(toggle);
  input.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
  function bubble(role, text) {
    const mine = role === 'user';
    const el = h('div', { style: { alignSelf: mine ? 'flex-end' : 'flex-start', maxWidth: '85%', padding: '8px 12px', borderRadius: 'var(--radius-lg)', border: '1px solid var(--border)', background: mine ? 'var(--primary)' : 'var(--surface-2)', color: mine ? 'var(--primary-foreground)' : 'var(--foreground)', whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: '14px' } }, text || '');
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }
  function toolNote(name) { log.appendChild(h('div', { class: 'empty-text' }, 'Tool: ' + name)); log.scrollTop = log.scrollHeight; }
  function render(messages) {
    log.replaceChildren();
    const visible = (messages || []).filter(function (m) { return m && (m.role === 'user' || m.role === 'assistant' || m.role === 'tool'); });
    if (!visible.length) { log.appendChild(h('p', { class: 'empty-text' }, 'Ask about ranked opportunities, research, or proposal drafts.')); return; }
    visible.forEach(function (m) {
      if (m.role === 'tool') { toolNote(m.tool_name || 'tool'); return; }
      bubble(m.role, m.content || '');
      (m.tool_calls || []).forEach(function (c) { if (c && c.name) toolNote(c.name); });
    });
  }
  async function ensureSession() {
    if (sessionId) return sessionId;
    const saved = window.localStorage.getItem(AGENT_SESSION_KEY);
    if (saved) {
      try {
        const session = await api('/api/agent/sessions/' + encodeURIComponent(saved));
        sessionId = session.id || saved;
        if (!loaded) { render(session.messages); loaded = true; }
        return sessionId;
      } catch (e) { window.localStorage.removeItem(AGENT_SESSION_KEY); }
    }
    const created = await api('/api/agent/sessions', { method: 'POST', body: {} });
    sessionId = created.id;
    window.localStorage.setItem(AGENT_SESSION_KEY, sessionId);
    if (!loaded) { render(created.messages); loaded = true; }
    return sessionId;
  }
  async function togglePanel() {
    const open = panel.style.display !== 'none';
    panel.style.display = open ? 'none' : 'flex';
    if (!open) {
      try { await ensureSession(); } catch (e) { bubble('assistant', e.message || String(e)); }
      input.focus();
    }
  }
  async function send() {
    const text = input.value.trim();
    if (!text || busy) return;
    busy = true;
    sendBtn.disabled = true;
    input.value = '';
    try {
      const id = await ensureSession();
      bubble('user', text);
      const pending = bubble('assistant', 'Thinking...');
      const result = await api('/api/agent/sessions/' + encodeURIComponent(id) + '/messages', { method: 'POST', body: { content: text } });
      pending.remove();
      (result.tool_calls || []).forEach(function (c) { if (c && c.name) toolNote(c.name); });
      bubble('assistant', result.text || (result.message && result.message.content) || '');
    } catch (e) { bubble('assistant', e.message || String(e)); }
    busy = false;
    sendBtn.disabled = false;
    input.focus();
  }
}
function navLink(item, activeKey) {
  const link = h('a', { class: 'nav-link' + (item.key === activeKey ? ' active' : ''), href: item.href }, h('img', { src: 'assets/icons/' + (item.icon || item.key) + '.svg', alt: '', class: 'nav-icon' }), h('span', {}, item.label));
  const dot = h('span', { class: 'live-dot', style: { display: 'none', marginLeft: 'auto' } });
  const count = h('span', { class: 'nav-count', style: { display: 'none', marginLeft: '0' } });
  link.appendChild(dot);
  link.appendChild(count);
  countEls[item.key] = { dot, count };
  return link;
}
export function setActions(...nodes) {
  if (!actionsEl) { pendingActions = nodes; return; }
  actionsEl.replaceChildren();
  nodes.forEach((node) => { if (Array.isArray(node)) node.forEach((n) => { if (n) actionsEl.appendChild(n); }); else if (node) actionsEl.appendChild(node); });
}
export function mount(pageTitle, activeKey, opts = {}) {
  document.title = pageTitle + ' - Project Radar';
  document.body.innerHTML = '';
  countEls = {};
  const shell = h('div', { class: 'app-shell' });
  const sidebar = h('aside', { class: 'sidebar' });
  sidebar.appendChild(h('div', { class: 'brand' }, h('img', { src: 'assets/brand/logo-mark.svg', alt: '', class: 'brand-logo' }), h('span', { class: 'brand-name' }, 'Project Radar')));
  const nav = h('nav', { class: 'nav' });
  NAV_GROUPS.forEach((group) => {
    const box = h('div', { class: 'nav-group' }, h('div', { class: 'nav-group-label' }, group.label));
    group.items.forEach((item) => { box.appendChild(navLink(item, activeKey)); });
    nav.appendChild(box);
  });
  const settingsBox = h('div', { class: 'nav-group nav-settings' });
  settingsBox.appendChild(navLink(SETTINGS_ITEM, activeKey));
  nav.appendChild(settingsBox);
  sidebar.appendChild(nav);
  const mainWrap = h('div', { class: 'main-wrap' });
  const header = h('header', { class: 'page-header' });
  const headLeft = h('div', {});
  headLeft.appendChild(h('h1', { class: 'page-title' }, pageTitle));
  if (opts.description) headLeft.appendChild(h('p', { class: 'page-desc' }, opts.description));
  header.appendChild(headLeft);
  actionsEl = h('div', { class: 'page-actions' });
  header.appendChild(actionsEl);
  const initial = opts.actions || pendingActions || [];
  pendingActions = null;
  initial.forEach((node) => { if (node) actionsEl.appendChild(node); });
  const main = h('main', { class: 'page-body', id: 'main' });
  mainWrap.appendChild(header);
  mainWrap.appendChild(main);
  shell.appendChild(sidebar);
  shell.appendChild(mainWrap);
  document.body.appendChild(shell);
  updateLiveCounts();
  window.setInterval(updateLiveCounts, 10000);
  installAgentDrawer(activeKey);
  return main;
}
export function table(columns, rows) {
  const wrap = h('div', { class: 'table-wrap' });
  const tbl = h('table', { class: 'table' });
  const thead = h('thead', {});
  const headRow = h('tr', {});
  columns.forEach((col) => {
    const cls = [col.className || '', col.align === 'right' ? 'num' : ''].filter(Boolean).join(' ');
    const attrs = {};
    if (cls) attrs.class = cls;
    if (col.width) attrs.style = { width: col.width };
    if (col.align) attrs.style = Object.assign({}, attrs.style || {}, { textAlign: col.align });
    headRow.appendChild(h('th', attrs, col.label));
  });
  thead.appendChild(headRow);
  tbl.appendChild(thead);
  const tbody = h('tbody', {});
  if (!rows || rows.length === 0) {
    const tr = h('tr', {});
    tr.appendChild(h('td', { colspan: String(columns.length), class: 'table-empty' }, 'No items'));
    tbody.appendChild(tr);
  } else {
    rows.forEach((row) => {
      const tr = h('tr', {});
      if (row && row.id) tr.dataset.id = String(row.id);
      columns.forEach((col) => {
        let val = row[col.key];
        if (col.render) val = col.render(val, row);
        const cls = [col.className || '', col.align === 'right' ? 'num' : ''].filter(Boolean).join(' ');
        const attrs = {};
        if (cls) attrs.class = cls;
        if (col.align) attrs.style = { textAlign: col.align };
        const td = h('td', attrs);
        if (val instanceof Node) td.appendChild(val);
        else if (val === null || val === undefined || val === '') td.textContent = '-';
        else td.textContent = String(val);
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
  }
  tbl.appendChild(tbody);
  wrap.appendChild(tbl);
  return wrap;
}
export function badge(status) {
  const s = status === null || status === undefined ? 'unknown' : String(status);
  const slug = s.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  const good = ['done', 'submitted', 'won', 'approved', 'ok', 'allow', 'completed', 'active'];
  const bad = ['failed', 'denied', 'deny', 'lost', 'error', 'rejected'];
  let kind = 'faint';
  if (s === 'running' || s === 'waiting_human') kind = 'live';
  else if (good.includes(s.toLowerCase())) kind = 'good';
  else if (bad.includes(s.toLowerCase())) kind = 'bad';
  const label = s.replace(/_/g, ' ');
  const text = label.charAt(0).toUpperCase() + label.slice(1);
  return h('span', { class: 'badge status st-' + slug }, h('span', { class: 'badge-dot dot-' + kind }), text);
}
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function pad2(n) { return String(n).padStart(2, '0'); }
export function fmtDate(iso) {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return MONTHS[d.getMonth()] + ' ' + d.getDate() + ', ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
}
export function fmtRelative(iso) {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  const diff = Date.now() - d.getTime();
  if (diff < 0) return MONTHS[d.getMonth()] + ' ' + d.getDate();
  if (diff < 60000) return 'just now';
  if (diff < 3600000) return Math.floor(diff / 60000) + ' min ago';
  if (diff < 86400000) return Math.floor(diff / 3600000) + ' h ago';
  return MONTHS[d.getMonth()] + ' ' + d.getDate();
}
export function fmtMoney(min, max, currency) {
  const cur = currency || 'USD';
  const hasMin = min !== null && min !== undefined && min !== '';
  const hasMax = max !== null && max !== undefined && max !== '';
  if (!hasMin && !hasMax) return '-';
  const fmt = (n) => Number(n).toLocaleString('en-US');
  if (hasMin && hasMax && Number(min) === Number(max)) return fmt(min) + ' ' + cur;
  if (hasMin && hasMax) return fmt(min) + '–' + fmt(max) + ' ' + cur;
  return (hasMax ? 'up to ' : 'from ') + fmt(hasMin ? min : max) + ' ' + cur;
}
export function shortId(id) {
  if (!id) return '-';
  return String(id).slice(-8);
}
export function toast(msg) {
  let box = document.querySelector('.toast-box');
  if (!box) { box = h('div', { class: 'toast-box' }); document.body.appendChild(box); }
  const el = h('div', { class: 'toast' }, String(msg));
  box.appendChild(el);
  window.setTimeout(() => { el.style.opacity = '0'; window.setTimeout(() => { el.remove(); }, 300); }, 3500);
}
export function poll(fn, ms) {
  let stopped = false;
  const run = async () => { if (stopped) return; try { await fn(); } catch (e) { /* retry on next tick */ } };
  run();
  const id = window.setInterval(run, ms || 5000);
  return () => { stopped = true; window.clearInterval(id); };
}
