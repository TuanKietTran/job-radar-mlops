// radar/web/assets/saved-views.js
// Saved explorer filter views, persisted in localStorage.
// Exports: loadViews, saveView, deleteView.

const STORAGE_KEY = 'radar.saved-views.v1';
const MAX_NAME_LENGTH = 100;

function isPlainObject(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return false;
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

function isJsonValue(value, seen) {
  if (value === null) return true;
  if (typeof value === 'string' || typeof value === 'boolean') return true;
  if (typeof value === 'number') return Number.isFinite(value);
  if (Array.isArray(value)) {
    if (seen.has(value)) return false;
    seen.add(value);
    const ok = value.every((item) => isJsonValue(item, seen));
    seen.delete(value);
    return ok;
  }
  if (isPlainObject(value)) {
    if (seen.has(value)) return false;
    seen.add(value);
    const ok = Object.values(value).every((item) => isJsonValue(item, seen));
    seen.delete(value);
    return ok;
  }
  return false;
}

function cleanName(name) {
  if (typeof name !== 'string') return '';
  const trimmed = name.trim();
  if (trimmed.length === 0 || trimmed.length > MAX_NAME_LENGTH) return '';
  return trimmed;
}

function cloneFilters(filters) {
  return JSON.parse(JSON.stringify(filters));
}

function readRaw() {
  try {
    if (typeof localStorage === 'undefined') return null;
    return localStorage.getItem(STORAGE_KEY);
  } catch (e) {
    return null;
  }
}

function writeViews(views) {
  try {
    if (typeof localStorage === 'undefined') return false;
    localStorage.setItem(STORAGE_KEY, JSON.stringify(views));
    return true;
  } catch (e) {
    return false;
  }
}

export function loadViews() {
  const raw = readRaw();
  if (!raw) return {};
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (e) {
    return {};
  }
  if (!isPlainObject(parsed)) return {};
  const views = {};
  for (const [name, filters] of Object.entries(parsed)) {
    if (cleanName(name) !== name) continue;
    if (!isPlainObject(filters) || !isJsonValue(filters, new Set())) continue;
    views[name] = cloneFilters(filters);
  }
  return views;
}

export function saveView(name, filters) {
  const clean = cleanName(name);
  if (!clean) return false;
  if (!isPlainObject(filters) || !isJsonValue(filters, new Set())) return false;
  const views = loadViews();
  views[clean] = cloneFilters(filters);
  return writeViews(views);
}

export function deleteView(name) {
  const clean = cleanName(name);
  if (!clean) return false;
  const views = loadViews();
  if (!Object.prototype.hasOwnProperty.call(views, clean)) return false;
  delete views[clean];
  return writeViews(views);
}
