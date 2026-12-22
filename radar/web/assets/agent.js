// radar/web/assets/agent.js
// Full-page chat with the built-in radar-agent. Session id is shared
// with the floating drawer in app.js via localStorage.
import { api, mount, h, toast } from './app.js';

const SESSION_KEY = 'radar-agent-session-id';
let sessionId = null;
let busy = false;

const newBtn = h('button', { class: 'btn btn-sm btn-outline', onclick: function () { startNew(); } }, 'New session');
const main = mount('Agent', 'agent', { description: 'Radar internal intelligence agent. Real submissions stay off.', actions: [newBtn] });
const stack = h('div', { class: 'stack' });
main.appendChild(stack);
const err = h('p', { class: 'notice notice-bad' });
err.style.display = 'none';
stack.appendChild(err);
const card = h('div', { class: 'card' });
const log = h('div', { class: 'card-content', id: 'agentLog', style: { display: 'flex', flexDirection: 'column', gap: '10px', minHeight: '320px', maxHeight: '62vh', overflowY: 'auto' } });
card.appendChild(log);
const input = h('textarea', { id: 'agentInput', rows: '3', placeholder: 'Ask the agent. Enter sends, Shift+Enter adds a line.' });
input.style.width = '100%';
const sendBtn = h('button', { class: 'btn btn-sm', onclick: function () { send(); } }, 'Send');
const formRow = h('div', { style: { display: 'flex', gap: '8px', alignItems: 'flex-end', padding: '0 20px 20px' } }, input, sendBtn);
card.appendChild(formRow);
stack.appendChild(card);
input.addEventListener('keydown', function (e) {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
});

function showError(e) { err.textContent = e.message || String(e); err.style.display = ''; }
function bubble(role, text) {
  const mine = role === 'user';
  const el = h('div', { style: { alignSelf: mine ? 'flex-end' : 'flex-start', maxWidth: '82%', padding: '10px 14px', borderRadius: 'var(--radius-lg)', border: '1px solid var(--border)', background: mine ? 'var(--primary)' : 'var(--surface-2)', color: mine ? 'var(--primary-foreground)' : 'var(--foreground)', whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: '14px' } }, text || '');
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
  return el;
}
function toolNote(name) {
  const el = h('div', { class: 'empty-text', style: { alignSelf: 'flex-start' } }, 'Tool: ' + name);
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
}
function renderMessages(messages) {
  log.replaceChildren();
  const visible = (messages || []).filter(function (m) { return m && (m.role === 'user' || m.role === 'assistant' || m.role === 'tool'); });
  if (!visible.length) {
    log.appendChild(h('div', { class: 'empty' }, h('div', { class: 'empty-title' }, 'No messages yet'), h('p', { class: 'empty-text' }, 'Ask about ranked opportunities, research, or proposal drafts.')));
    return;
  }
  visible.forEach(function (m) {
    if (m.role === 'tool') { toolNote(m.tool_name || 'tool'); return; }
    bubble(m.role, m.content || '');
    (m.tool_calls || []).forEach(function (c) { if (c && c.name) toolNote(c.name); });
  });
}
async function ensureSession() {
  if (sessionId) return sessionId;
  const saved = window.localStorage.getItem(SESSION_KEY);
  if (saved) {
    try {
      const session = await api('/api/agent/sessions/' + encodeURIComponent(saved));
      sessionId = session.id || saved;
      renderMessages(session.messages);
      return sessionId;
    } catch (e) { window.localStorage.removeItem(SESSION_KEY); }
  }
  const created = await api('/api/agent/sessions', { method: 'POST', body: {} });
  sessionId = created.id;
  window.localStorage.setItem(SESSION_KEY, sessionId);
  renderMessages(created.messages);
  return sessionId;
}
async function startNew() {
  if (busy) return;
  sessionId = null;
  window.localStorage.removeItem(SESSION_KEY);
  err.style.display = 'none';
  try { await ensureSession(); toast('New agent session'); input.focus(); } catch (e) { showError(e); }
}
async function send() {
  const text = input.value.trim();
  if (!text || busy) return;
  busy = true;
  sendBtn.disabled = true;
  err.style.display = 'none';
  input.value = '';
  try {
    const id = await ensureSession();
    bubble('user', text);
    const pending = bubble('assistant', 'Thinking...');
    const result = await api('/api/agent/sessions/' + encodeURIComponent(id) + '/messages', { method: 'POST', body: { content: text } });
    pending.remove();
    (result.tool_calls || []).forEach(function (c) { if (c && c.name) toolNote(c.name); });
    bubble('assistant', result.text || (result.message && result.message.content) || '');
  } catch (e) { showError(e); }
  busy = false;
  sendBtn.disabled = false;
  input.focus();
}
ensureSession().then(function () { input.focus(); }).catch(showError);
