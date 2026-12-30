// Documents between the archive and agents, the pure part. No DOM, no I/O: node-tested
// (tests/js/docsdrag.test.mjs). What a drag carries, drop decisions, request bodies, grid keys,
// sizes, the long-press timer.
export const CHECK_MAX = 20,
  LONG_MS = 500,
  SLOP = 10;
export const PATH_MAX = 1024,
  TAGS_MAX = 20;
const idOk = (v) => typeof v === 'string' && /^[A-Za-z0-9_.-]{1,64}$/.test(v);
const refOk = (v) => typeof v === 'string' && v.length <= 200 && /^[^/]+\/[^/]+$/.test(v);
const pathOk = (v) =>
  typeof v === 'string' && v.length > 0 && v.length <= PATH_MAX && !v.includes('\0');

/** What a drag of the page carries (core's kind and payload); a foreign or malformed payload
 *  decodes to null (a drop never trusts it). */
export function decodeDrag(kind, o) {
  if (!o || typeof o !== 'object') return null;
  if (kind === 'doc' && idOk(o.id)) return { t: 'doc', id: o.id };
  if (kind === 'agent-file' && refOk(o.ref) && pathOk(o.path))
    return { t: 'file', ref: o.ref, path: o.path };
  return null;
}
/** The drop decision. zone: { kind: 'agent'|'archive', ref? } -> null | { do: 'attach'|'send', ... }. */
export function dropAction(payload, zone) {
  if (!payload || !zone) return null;
  if (payload.t === 'doc') {
    if (zone.kind === 'agent' && refOk(zone.ref))
      return { do: 'attach', id: payload.id, ref: zone.ref };
    return null;
  }
  return zone.kind === 'archive' ? { do: 'send', ref: payload.ref, path: payload.path } : null;
}

// ---- request bodies (the routes of the server; confirm is its rail, via is added by the SDK) ----
export const forcedFile = (doc) =>
  !!doc && (/^image\//.test(doc.mime || '') || doc.content_len === 0);
export const attachBody = (ref, withFile) => ({ agent: ref, with_file: !!withFile, confirm: true });
const csv = (s) =>
  [
    ...new Set(
      (Array.isArray(s) ? s : String(s || '').split(','))
        .map((x) => String(x).trim())
        .filter(Boolean),
    ),
  ].slice(0, TAGS_MAX);
export function sendBody(ref, path, preview, f) {
  const b = {
    agent: ref,
    path,
    sha256: preview.sha256,
    title: String(f.title || '')
      .trim()
      .slice(0, 200),
    tags: csv(f.tags),
    create_missing_tags: !!f.create_missing,
    confirm: true,
  };
  for (const [k, v] of [
    ['correspondent', f.correspondent],
    ['document_type', f.document_type],
    ['created', f.created],
  ])
    if (v && String(v).trim()) b[k] = String(v).trim();
  return b;
}
export const sendReady = (preview, f) =>
  !!preview && /^[0-9a-f]{64}$/.test(preview.sha256 || '') && !!String(f.title || '').trim();
export const polling = (status, tries) =>
  (status === 'pending' || status === 'started') && tries < 60;

// ---- grid keys (the Documents page: j k h l), labels and sizes ----------------------------------
export function gridMove(i, key, cols, n) {
  if (!n) return -1;
  const to = { j: i + cols, k: i - cols, l: i + 1, h: i - 1 }[key];
  return to === undefined || to < 0 || to >= n ? Math.max(0, Math.min(i, n - 1)) : to;
}
export const sizeText = (n) =>
  n === null || n === undefined
    ? ''
    : n < 1024
      ? n + ' B'
      : n < 1048576
        ? (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB'
        : (n / 1048576).toFixed(1) + ' MB';
/** The name of a document in lists, drags and pills: its title, never its id. */
export const docLabel = (d) => String(d.title || '').slice(0, 60) || 'Untitled document';

/** Long-press on touch (no drag there): down(x,y,t) arms it, move cancels past SLOP, tick(t) -> true
 *  once when LONG_MS passed, up() disarms. */
export function createLongPress(ms = LONG_MS, slop = SLOP) {
  let s = null;
  return {
    down(x, y, t) {
      s = { x, y, t, fired: false };
    },
    move(x, y) {
      if (s && Math.hypot(x - s.x, y - s.y) > slop) s = null;
    },
    tick(t) {
      if (s && !s.fired && t - s.t >= ms) {
        s.fired = true;
        return true;
      }
      return false;
    },
    up() {
      const f = !!(s && s.fired);
      s = null;
      return f;
    },
    get armed() {
      return !!s && !s.fired;
    },
  };
}

/** The "as of" note of a list: the local time, and since when it is out of date. */
export function staleText(stale, asOf, clock) {
  const at = stale?.since || asOf;
  const when = at ? clock(at) : '';
  if (stale) return when ? `out of date since ${when}` : 'out of date';
  return when ? `as of ${when}` : '';
}
