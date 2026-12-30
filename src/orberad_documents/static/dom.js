// A small element builder. Text only ever becomes text nodes: titles, tags and names come from
// scanned documents of other people.
const PREFIX = 'orberad.documents.';

const usable = (kid) => kid !== null && kid !== undefined && kid !== false && kid !== '';

/** `h(tag, attrs, ...kids)`: class, text, dataset, on<event>, boolean properties (checked,
 *  disabled, hidden, selected), value; anything else is an attribute. */
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) setOne(el, name, value);
  el.append(...kids.flat(2).filter(usable));
  return el;
}
function setOne(el, name, value) {
  if (value === undefined || value === null) return;
  if (name === 'class') el.className = value;
  else if (name === 'text') el.textContent = String(value);
  else if (name === 'dataset') Object.assign(el.dataset, value);
  else if (typeof value === 'function') el.addEventListener(name.slice(2), value);
  else if (['checked', 'disabled', 'hidden', 'selected'].includes(name)) el[name] = !!value;
  else if (name === 'value') el.value = value;
  else el.setAttribute(name, String(value));
}
/** Replace the children of `el`. */
export const clear = (el, ...kids) => el.replaceChildren(...kids.flat(2).filter(usable));
export function debounce(fn, ms) {
  let timer = 0;
  const out = (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
  out.cancel = () => clearTimeout(timer);
  return out;
}
export const isPhone = () => matchMedia('(max-width: 719px)').matches;
/** A choice kept on this device (localStorage orberad.documents.*). */
export function load(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(PREFIX + key)) ?? fallback;
  } catch {
    return fallback;
  }
}
export function save(key, value) {
  try {
    localStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // storage is off or full: the choice lasts as long as the page
  }
}
/** A `#rrggbb` of the archive, else nothing: it goes into a style property. */
export const safeColour = (c) => (/^#[0-9a-fA-F]{6}$/.test(c || '') ? c : '');
/** A link to an http(s) address of a source; null for anything else. */
export function openLink(url, label) {
  if (!/^https?:\/\//i.test(url || '')) return null;
  return h('a', {
    class: 'btn',
    href: url,
    target: '_blank',
    rel: 'noopener noreferrer',
    text: label,
  });
}
/** The local time of an ISO stamp, "14:02". */
export function clock(iso) {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return '';
  return at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
}
export const button = (text, onclick, extra = {}) =>
  h('button', {
    type: 'button',
    ...extra,
    class: ['btn', extra.class].filter(Boolean).join(' '),
    text,
    onclick,
  });
