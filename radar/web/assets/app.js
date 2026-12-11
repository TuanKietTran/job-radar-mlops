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
function navLink(item, activeKey) {
  const link = h('a', { class: 'nav-link' + (item.key === activeKey ? ' active' : ''), href: item.href }, h('img', { src: 'assets/icons/' + item.key + '.svg', alt: '', class: 'nav-icon' }), h('span', {}, item.label));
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
