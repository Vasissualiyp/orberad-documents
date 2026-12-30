// The sheets for choosing and looking: pick an agent, preview a document, pick a document.
import { button, clear, clock, debounce, h, openLink } from './dom.js';
import { errText } from './api.js';
import { agentName, stateLabel } from './context.js';
import { docLabel, sizeText, staleText } from './docsdrag.js';
import { tagChip } from './cards.js';
import { attachSheet } from './attach.js';

const TEXT_PAGE = 2000;

/** Put `@doc:<id>` into the message box that is seen, else onto the clipboard. */
export async function insertToken(ctx, id, { copy = false } = {}) {
  const text = `@doc:${id}`;
  const box = !copy && ctx.box();
  if (box) return box.chat.insert(text); // core sets it apart with spaces
  if (await ctx.sdk.ui.copy(text)) ctx.toast(`Copied ${text}`);
  else ctx.toast(`Could not copy. The reference is ${text}`, { tone: 'warn' });
}

/** -> the ref of the chosen agent, or null when the sheet was closed. */
export function pickAgent(ctx, title) {
  return new Promise((resolve) => {
    let done = false;
    let sheet = null;
    const fin = (value) => {
      if (done) return;
      done = true;
      resolve(value);
      sheet?.close();
    };
    const q = h('input', {
      type: 'search',
      placeholder: 'Filter agents',
      'aria-label': 'Filter agents',
      'data-autofocus': '',
      'data-testid': 'dpick-q',
    });
    const list = h('div', { class: 'dpick' });
    const draw = () => {
      const wanted = q.value.toLowerCase();
      const found = ctx
        .agents()
        .filter((c) => `${agentName(c)} ${c.place || ''}`.toLowerCase().includes(wanted))
        .slice(0, 40);
      clear(
        list,
        found.map((c) =>
          h(
            'button',
            {
              type: 'button',
              class: 'dpick-row',
              dataset: { testid: 'dpick-agent', agent: c.ref },
              onclick: () => fin(c.ref),
            },
            h('span', { text: agentName(c) }),
            h('small', { text: [c.place, stateLabel(c)].filter(Boolean).join(' · ') }),
          ),
        ),
        !found.length && h('p', { class: 'muted', text: 'No agent can take files right now.' }),
      );
    };
    q.addEventListener('input', draw);
    draw();
    sheet = ctx.sdk.ui.sheet(title, h('div', { class: 'dform' }, q, list), {
      onClose: () => fin(null),
    });
  });
}

function facts(doc) {
  const rows = [
    ['Correspondent', doc.correspondent?.name],
    ['Type', doc.document_type?.name],
    ['Date', doc.created],
    ['Pages', doc.pages],
    ['Size', sizeText(doc.size)],
    ...(doc.custom_fields || []),
  ];
  return h(
    'dl',
    { class: 'dfacts' },
    rows.filter(([, v]) => v).map(([k, v]) => [h('dt', { text: k }), h('dd', { text: v })]),
  );
}

/** The text in pieces, more on request. */
function textPart(ctx, id) {
  const pre = h('pre', { class: 'dtext', 'data-testid': 'doc-text' });
  const note = h('p', { class: 'muted', role: 'status', text: 'Loading the text…' });
  const more = button('More text', () => load(), { class: 'dmore-text', hidden: true });
  let offset = 0;
  async function load() {
    more.disabled = true;
    try {
      const got = await ctx.client.text(id, offset, TEXT_PAGE);
      pre.append(got.text);
      offset = got.offset + got.text.length;
      note.textContent = offset ? '' : 'This document has no text.';
      note.hidden = !!offset;
      more.hidden = !(got.text && offset < got.total);
      more.textContent = 'More text';
    } catch (error) {
      note.hidden = false;
      note.textContent = `Could not load the text. ${errText(error)}`;
      more.textContent = 'Try again';
      more.hidden = false;
    }
    more.disabled = false;
  }
  load();
  return [pre, note, more];
}

function previewBody(ctx, answer) {
  const doc = answer.doc;
  const given = answer.agents || [];
  const image =
    ctx.can('thumb') &&
    h('img', { class: 'dpreview-img', src: ctx.client.thumbSrc(doc.id), alt: doc.title });
  if (image) image.addEventListener('error', () => image.remove());
  return [
    h('h3', { class: 'dpreview-title', text: doc.title }),
    h('div', { class: 'dtags' }, (doc.tags || []).map(tagChip)),
    h('div', { class: 'dpreview-top' }, image, facts(doc)),
    given.length > 0 &&
      h('p', {
        class: 'muted',
        text: `Given to ${given.map((ref) => ctx.agentName(ref)).join(', ')}`,
      }),
    h(
      'div',
      { class: 'dactions' },
      button(
        'Give to agent…',
        async () => {
          const ref = await pickAgent(ctx, 'Give to which agent?');
          if (ref) attachSheet(ctx, doc.id, ref, 'click');
        },
        { class: 'primary', 'data-testid': 'dprev-give' },
      ),
      button('Copy @doc token', () => insertToken(ctx, doc.id, { copy: true })),
      openLink(doc.url, 'Open in archive'),
    ),
    ctx.can('text') && textPart(ctx, doc.id),
  ];
}

export function previewSheet(ctx, id) {
  const body = h(
    'div',
    { class: 'dform dpreview', 'data-testid': 'doc-preview' },
    h('p', { class: 'muted', text: 'Loading…' }),
  );
  const fill = async () => {
    try {
      await ctx.loadStatus();
      const answer = await ctx.client.doc(id);
      if (!answer.doc) return clear(body, h('p', { class: 'muted', text: noSource(answer) }));
      const stale = answer.stale && staleText(answer.stale, answer.as_of, clock);
      clear(body, stale && h('p', { class: 'dstale', text: stale }), previewBody(ctx, answer));
    } catch (error) {
      clear(
        body,
        h('p', { class: 'derr', text: errText(error) }),
        button('Try again', fill, { class: 'dretry' }),
      );
    }
  };
  ctx.sdk.ui.sheet('Document', body, { wide: true });
  fill();
}

/** The sentence when there is no source to ask. */
export function noSource(answer) {
  if (!answer.why || answer.why === 'no document source is set')
    return 'No document source. Set `[plugins.documents] source` in the config file (see the plugin’s README).';
  return `No document source: ${answer.why}.`;
}

/** The composer's "From your archive…": search, pick, give to this agent. */
export function pickerSheet(ctx, ref) {
  const q = h('input', {
    type: 'search',
    placeholder: 'Search documents',
    'aria-label': 'Search documents',
    'data-autofocus': '',
    'data-testid': 'dpicker-q',
  });
  const list = h('div', { class: 'dpick' });
  let seq = 0;
  const say = (text, cls = 'muted') => clear(list, h('p', { class: cls, text }));
  async function draw() {
    const mine = ++seq;
    try {
      await ctx.loadStatus();
      const answer = await ctx.client.docs(
        new URLSearchParams({ limit: '15', ...(q.value ? { q: q.value } : {}) }),
      );
      if (mine !== seq) return;
      if (!answer.docs) return say(noSource(answer));
      if (!answer.docs.length) return say('No documents match.');
      clear(
        list,
        answer.docs.map((d) =>
          h(
            'button',
            {
              type: 'button',
              class: 'dpick-row',
              dataset: { testid: 'dpicker-doc', docId: d.id },
              onclick: () => attachSheet(ctx, d.id, ref, 'click'),
            },
            h('span', { text: docLabel(d) }),
            h('small', { text: d.correspondent?.name || d.created || '' }),
          ),
        ),
      );
    } catch (error) {
      if (mine !== seq) return;
      say(errText(error), 'derr');
      list.append(button('Try again', draw, { class: 'dretry' }));
    }
  }
  const later = debounce(draw, 250);
  q.addEventListener('input', () => {
    seq++; // an answer to the old words is not shown under the new ones
    say('Searching…');
    later();
  });
  say('Searching…');
  ctx.sdk.ui.sheet('From your archive', h('div', { class: 'dform' }, q, list), {
    onClose: () => {
      later.cancel();
      seq++;
    },
  });
  draw();
}
