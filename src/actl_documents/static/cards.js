// A document card (grid) or row (list), its menu and the long press of a finger.
import { button, h, safeColour } from './dom.js';
import { createLongPress, docLabel, LONG_MS } from './docsdrag.js';
import { agentName } from './context.js';
import { attachSheet } from './attach.js';
import { insertToken, pickAgent, previewSheet } from './sheets.js';

/** The actions of a document, on its ⋯ button, a right click and a long press. */
export function docMenu(ctx, doc, at, via = 'click') {
  const items = [
    { label: 'Preview', run: () => previewSheet(ctx, doc.id) },
    {
      label: 'Give to agent…',
      run: async () => {
        const ref = await pickAgent(ctx, 'Give to which agent?');
        if (ref) attachSheet(ctx, doc.id, ref, via);
      },
    },
    { label: 'Copy @doc token', run: () => insertToken(ctx, doc.id, { copy: true }) },
  ];
  if (/^https?:\/\//i.test(doc.url || ''))
    items.push({
      label: 'Open in archive',
      run: () => window.open(doc.url, '_blank', 'noopener,noreferrer'),
    });
  ctx.sdk.ui.menu(at, items, { title: docLabel(doc) });
}

/** A long press (touch) or a right click opens `fire()`. */
export function longPress(el, fire) {
  const lp = createLongPress();
  let timer = 0,
    fired = false;
  const go = () => {
    if (fired) return;
    fired = true;
    // the click that ends the press must not land on the menu's backdrop and close it
    const eat = (ev) => {
      ev.stopImmediatePropagation();
      ev.preventDefault();
    };
    document.addEventListener('click', eat, { capture: true, once: true });
    setTimeout(() => document.removeEventListener('click', eat, true), 700);
    fire();
  };
  el.addEventListener('pointerdown', (e) => {
    fired = false;
    if (e.pointerType !== 'touch') return;
    const t0 = performance.now();
    lp.down(e.clientX, e.clientY, t0);
    timer = setTimeout(() => {
      if (lp.tick(t0 + LONG_MS)) go();
    }, LONG_MS);
  });
  el.addEventListener('pointermove', (e) => {
    lp.move(e.clientX, e.clientY);
    if (!lp.armed) clearTimeout(timer);
  });
  for (const t of ['pointerup', 'pointercancel'])
    el.addEventListener(t, () => {
      clearTimeout(timer);
      lp.up();
    });
  el.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    go();
  });
  el.addEventListener(
    'click',
    (e) => {
      if (!fired) return;
      fired = false;
      e.stopImmediatePropagation();
      e.preventDefault();
    },
    true,
  );
}

/** A glyph where there is no thumbnail. */
function thumb(ctx, doc) {
  const glyph = h('span', { class: 'dthumb dglyph', 'aria-hidden': 'true', text: '▤' });
  if (!ctx.can('thumb')) return glyph;
  const img = h('img', {
    class: 'dthumb',
    src: ctx.client.thumbSrc(doc.id),
    alt: doc.title,
    loading: 'lazy',
    draggable: 'false',
  });
  img.addEventListener('error', () => img.replaceWith(glyph));
  return img;
}

export function tagChip(tag) {
  const chip = h('i', { class: 'dtag', text: tag.name });
  const colour = safeColour(tag.colour);
  if (colour) {
    chip.classList.add('dcoloured');
    chip.style.setProperty('--tag', colour);
  }
  return chip;
}

function meta(ctx, doc) {
  const tags = doc.tags || [],
    given = doc.agents || [];
  const pages = doc.pages ? `${doc.pages} page${doc.pages === 1 ? '' : 's'}` : '';
  return h(
    'div',
    { class: 'dmeta' },
    h('b', { class: 'dtitle', text: doc.title }),
    h('small', {
      text: [doc.correspondent?.name, doc.created, pages].filter(Boolean).join(' · '),
    }),
    h(
      'span',
      { class: 'dtags' },
      tags.slice(0, 3).map(tagChip),
      tags.length > 3 && h('i', { class: 'dtag', text: `+${tags.length - 3}` }),
    ),
    given.length > 0 &&
      h(
        'span',
        { class: 'dag' },
        given.slice(0, 3).map((ref) => {
          const name = agentName(ctx.card(ref));
          return h('i', { class: 'dtag link', title: `Given to ${name}`, text: `⛓ ${name}` });
        }),
        given.length > 3 && h('i', { class: 'dtag link', text: `+${given.length - 3}` }),
      ),
  );
}

function dragSource(ctx, el, doc) {
  el.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'touch' || event.button > 0) return; // a finger uses the menu
    if (event.target.closest('button')) return;
    ctx.offerAgents?.();
    ctx.sdk.dnd.start('doc', { id: doc.id, label: docLabel(doc) }, event);
  });
}

export function card(ctx, doc) {
  const more = button('⋯', (e) => docMenu(ctx, doc, e.currentTarget), {
    class: 'icon-btn quiet dmore',
    'aria-label': `Actions: ${docLabel(doc)}`,
  });
  const el = h(
    'article',
    {
      class: 'dc',
      tabindex: '0',
      role: 'listitem',
      dataset: { docId: doc.id, testid: 'doc-card' },
      title: 'Drag onto an agent or into a message',
    },
    thumb(ctx, doc),
    meta(ctx, doc),
    more,
  );
  dragSource(ctx, el, doc);
  el.addEventListener('click', (e) => {
    if (e.target.closest('button')) return;
    if (e.shiftKey) insertToken(ctx, doc.id);
    else previewSheet(ctx, doc.id);
  });
  el.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target === el) {
      e.preventDefault();
      previewSheet(ctx, doc.id);
    }
  });
  longPress(el, () => docMenu(ctx, doc, more, 'click'));
  return el;
}
