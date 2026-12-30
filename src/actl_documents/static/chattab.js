// The "Documents" tab of an agent's chat: what it was given, and sending one of its files to the
// archive.
import { button, clear, clock, h } from './dom.js';
import { errText } from './api.js';
import { docLabel, sizeText } from './docsdrag.js';
import { noSource, previewSheet } from './sheets.js';
import { sendSheet } from './send.js';

const say = (el, text, cls = 'muted') => clear(el, h('p', { class: cls, text }));
function failed(el, error, again) {
  say(el, errText(error), 'derr');
  el.append(button('Try again', again, { class: 'dretry' }));
}
const when = (iso) => `${iso.slice(0, 10)} ${clock(iso)}`;

async function withdraw(ctx, ref, entry, title) {
  const ok = await ctx.sdk.ui.confirm({
    title: 'Withdraw this document?',
    body: `${ctx.agentName(ref)} can no longer read “${title}” with the documents tool. Files already in its folder stay.`,
    confirmLabel: 'Withdraw',
    danger: true,
  });
  if (!ok) return;
  try {
    await ctx.client.unlink(ref, entry.id, 'click');
    ctx.toast(`Withdrawn from ${ctx.agentName(ref)}`);
  } catch (error) {
    ctx.toast(errText(error), { tone: 'error' });
  }
}

function givenRow(ctx, ref, entry, title) {
  const n = entry.files?.length || 0;
  const name = title || `Document ${entry.id}`;
  return h(
    'li',
    { class: 'drow', dataset: { testid: 'dtab-given', docId: entry.id } },
    h(
      'button',
      { type: 'button', class: 'dname', onclick: () => previewSheet(ctx, entry.id) },
      h('span', { text: name }),
      h('small', {
        text: [when(entry.at), n && `${n} file${n === 1 ? '' : 's'}`].filter(Boolean).join(' · '),
      }),
    ),
    button('Withdraw', () => withdraw(ctx, ref, entry, name), {
      'data-testid': 'dtab-withdraw',
    }),
  );
}

/** The part "Given to this agent". -> {load} */
function givenPart(ctx, ref, shared) {
  const el = h('div', { 'data-testid': 'dtab-list' });
  let seq = 0;
  say(el, 'Loading…');
  async function load() {
    const mine = ++seq;
    try {
      const answer = await ctx.client.links(ref);
      if (mine !== seq) return;
      if (!answer.agents) return say(el, noSource(answer));
      const entries = answer.agents[ref] || [];
      if (!entries.length) return say(el, 'No document has been given to this agent.');
      let titles = new Map(),
        unread = null;
      try {
        const found = await ctx.client.docs(
          new URLSearchParams({ ids: entries.map((e) => e.id).join(','), limit: '100' }),
        );
        titles = new Map((found.docs || []).map((d) => [d.id, docLabel(d)]));
      } catch (error) {
        unread = error; // the links are still true and can be withdrawn
      }
      if (mine !== seq) return;
      shared.titles = titles;
      shared.entries = entries;
      clear(
        el,
        unread && h('p', { class: 'dstale', text: `Titles not loaded. ${errText(unread)}` }),
        h(
          'ul',
          { class: 'drows' },
          entries.map((e) => givenRow(ctx, ref, e, titles.get(e.id))),
        ),
      );
    } catch (error) {
      if (mine === seq) failed(el, error, load);
    }
  }
  return { el, load };
}

/** What to call a file: of a given document its title, else the file's own name. */
function fileName(file, shared) {
  const entry = shared.entries.find((e) => e.files?.includes(file.path));
  const title = entry && shared.titles.get(entry.id);
  if (!title) return file.name;
  return `${title} (${file.name.split('.').pop()})`;
}

/** The part "Send a file to the archive". -> {el, load} */
function sendPart(ctx, ref, shared) {
  const list = h('div', { 'data-testid': 'dtab-files' });
  const why = h('p', { class: 'derr', role: 'alert', hidden: true, 'data-testid': 'dtab-refused' });
  const path = h('input', {
    type: 'text',
    'aria-label': 'Path inside the agent’s folder',
    placeholder: 'Path inside the agent’s folder',
    'data-testid': 'dtab-path',
  });
  async function start(target) {
    why.hidden = true;
    if (!target) return;
    try {
      await sendSheet(ctx, ref, target, 'click');
    } catch (error) {
      why.textContent = errText(error);
      why.hidden = false;
    }
  }
  const form = h(
    'form',
    {
      class: 'dpathform',
      onsubmit: (e) => {
        e.preventDefault();
        start(path.value.trim());
      },
    },
    path,
    h('button', { type: 'submit', class: 'btn', 'data-testid': 'dtab-check', text: 'Check' }),
  );
  let seq = 0;
  async function load() {
    const mine = ++seq;
    try {
      const answer = await ctx.client.agentFiles(ref);
      if (mine !== seq) return;
      if (!answer.files.length) return say(list, 'No files to send yet.');
      clear(
        list,
        h(
          'ul',
          { class: 'drows' },
          answer.files.map((file) =>
            h(
              'li',
              { class: 'drow', dataset: { testid: 'dtab-file', path: file.path } },
              h(
                'span',
                { class: 'dname' },
                h('span', { text: fileName(file, shared) }),
                h('small', {
                  text: [
                    file.from === 'outbox' ? 'from its outbox' : 'given to it',
                    sizeText(file.bytes),
                  ]
                    .filter(Boolean)
                    .join(' · '),
                }),
              ),
              button('Send…', () => start(file.path), { 'data-testid': 'dtab-send' }),
            ),
          ),
        ),
      );
    } catch (error) {
      if (mine === seq) failed(list, error, load);
    }
  }
  say(list, 'Loading…');
  const el = h(
    'section',
    { class: 'dsend-part', dataset: { dcZone: 'archive' } },
    h('h3', { text: 'Send a file to the archive' }),
    list,
    form,
    why,
  );
  return { el, load };
}

export function mountTab(ctx) {
  return (el, slot) => {
    const root = h('div', { class: 'dtab', 'data-testid': 'documents-tab' });
    el.append(root);
    let off = null;
    let gone = false;
    const start = async () => {
      say(root, 'Loading…');
      try {
        const status = await ctx.loadStatus();
        if (gone) return;
        if (!status.source) return say(root, noSource(status));
        const shared = { titles: new Map(), entries: [] };
        const given = givenPart(ctx, slot.ref, shared);
        const send = ctx.can('upload') && sendPart(ctx, slot.ref, shared);
        const reload = async () => {
          await given.load();
          if (send) await send.load(); // after: a file of a given document is named by its title
        };
        clear(
          root,
          h(
            'div',
            { class: 'dtab-head' },
            h('h3', { text: 'Given to this agent' }),
            button('⟳', reload, { class: 'icon-btn quiet', 'aria-label': 'Load again' }),
          ),
          given.el,
          send && send.el,
        );
        off?.();
        off = ctx.sdk.events.on('x.documents.links', reload);
        reload();
      } catch (error) {
        if (!gone) failed(root, error, start);
      }
    };
    if (ctx.owner()) start();
    else say(root, 'Not available on this device.');
    return {
      update() {},
      destroy() {
        gone = true;
        off?.();
        root.remove();
      },
    };
  };
}
