// The send sheet: an agent's file into the archive. The server's preview is shown first; filing
// takes a press of "File".
import { button, clear, h } from './dom.js';
import { errText } from './api.js';
import { polling, sendBody, sendReady, sizeText, TAGS_MAX } from './docsdrag.js';

const POLL_MS = 1000;

/** Tags as chips with a box to add one. -> {el, values()} */
function tagField(initial, known) {
  const tags = [...initial];
  const list = h('span', { class: 'dtags' });
  const box = h('input', {
    type: 'text',
    list: 'dc-tags',
    'aria-label': 'Add a tag',
    placeholder: 'Add a tag',
    maxlength: '64',
    'data-testid': 'dsend-tag',
  });
  const draw = () =>
    clear(
      list,
      tags.map((name) =>
        h(
          'span',
          { class: 'dtag dchip' },
          h('span', { text: name }),
          button('×', () => (tags.splice(tags.indexOf(name), 1), draw()), {
            class: 'icon-btn quiet',
            'aria-label': `Remove the tag ${name}`,
          }),
        ),
      ),
    );
  const add = () => {
    for (const name of box.value.split(',').map((t) => t.trim()))
      if (name && !tags.includes(name) && tags.length < TAGS_MAX) tags.push(name);
    box.value = '';
    draw();
  };
  box.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      add();
    }
  });
  box.addEventListener('change', add);
  draw();
  return {
    el: h(
      'div',
      { class: 'field' },
      h('span', { text: 'Tags' }),
      list,
      box,
      h(
        'datalist',
        { id: 'dc-tags' },
        known.map((t) => h('option', { value: t.name })),
      ),
    ),
    values: () => {
      add();
      return tags;
    },
  };
}

function textField(label, testid, value, options) {
  const id = options ? `dc-${testid}` : null;
  const input = h('input', {
    type: testid === 'dsend-date' ? 'date' : 'text',
    value,
    'aria-label': label,
    list: id,
    'data-testid': testid,
  });
  const el = h(
    'label',
    { class: 'field' },
    h('span', { text: label }),
    input,
    id &&
      h(
        'datalist',
        { id },
        options.map((o) => h('option', { value: o.name })),
      ),
  );
  return { el, input };
}

/** Ask the archive's task once a second, for a minute at most; say what became of it. */
async function follow(ctx, task, line, alive) {
  let state = { status: 'pending' };
  let failed = 0;
  for (let n = 0; polling(state.status, n) && alive(); n++) {
    await new Promise((done) => setTimeout(done, POLL_MS));
    if (!alive()) return;
    try {
      state = await ctx.client.task(task);
      failed = 0;
    } catch {
      if (++failed >= 3) break;
    }
  }
  if (!alive()) return;
  if (state.status === 'success')
    line.textContent = state.document_id ? `Filed as #${state.document_id}` : 'Filed.';
  else if (state.status === 'failure')
    line.textContent = `The archive refused it: ${state.error || 'no reason given'}`;
  else line.textContent = 'Still processing; check the archive later.';
}

function fields(preview, meta) {
  const sg = preview.suggestion || {};
  const made = {
    title: textField('Title', 'dsend-title', sg.title || preview.name, null),
    tags: tagField(sg.tags || [], meta.tags || []),
    correspondent: textField(
      'Correspondent',
      'dsend-from',
      sg.correspondent || '',
      meta.correspondents || [],
    ),
    document_type: textField('Type', 'dsend-type', sg.document_type || '', meta.types || []),
    created: textField('Date', 'dsend-date', '', null),
  };
  const create = h('input', { type: 'checkbox', 'data-testid': 'dsend-create' });
  made.values = () => ({
    title: made.title.input.value,
    tags: made.tags.values(),
    correspondent: made.correspondent.input.value,
    document_type: made.document_type.input.value,
    created: made.created.input.value,
    create_missing: create.checked,
  });
  made.els = [
    made.title.el,
    made.tags.el,
    made.correspondent.el,
    made.document_type.el,
    made.created.el,
    h('label', { class: 'check' }, create, h('span', { text: 'Create missing tags' })),
  ];
  return made;
}

/** The sheet itself; `onFiled` runs once the archive has the file. */
function open(ctx, ref, path, preview, meta, via, onFiled) {
  let shut = false;
  let sheet = null;
  const f = fields(preview, meta);
  const why = h('p', { class: 'derr', role: 'alert', hidden: true });
  const file = button('File', () => go(), { class: 'primary', 'data-testid': 'dsend-ok' });
  const cancel = button('Cancel', () => sheet.close());
  const actions = h('div', { class: 'sheet-actions dactions' }, cancel, file);
  const dup = preview.duplicate;
  const body = h(
    'div',
    { class: 'dform', 'data-testid': 'dsend-sheet' },
    h('p', {
      class: 'muted dfile',
      text: `${preview.name} · ${sizeText(preview.bytes)} · ${preview.mime} · sha256 ${preview.sha256.slice(0, 12)}`,
    }),
    dup && h('p', { class: 'dwarn', text: `#${dup.id} ${dup.title} has the same title.` }),
    f.els,
    why,
    actions,
  );
  async function go() {
    const values = f.values();
    why.hidden = false;
    if (!sendReady(preview, values)) {
      why.textContent = 'A title is needed.';
      return;
    }
    why.hidden = true;
    file.disabled = true;
    try {
      const sent = await ctx.client.send(sendBody(ref, path, preview, values), via);
      const line = h('p', {
        role: 'status',
        'data-testid': 'dsend-progress',
        text: 'Sent to the archive, processing…',
      });
      clear(
        body,
        line,
        h('div', { class: 'sheet-actions dactions' }, button('Close', sheet.close)),
      );
      await follow(ctx, sent.task_id, line, () => !shut);
      onFiled?.();
    } catch (error) {
      why.textContent = errText(error);
      why.hidden = false;
      file.disabled = false;
    }
  }
  sheet = ctx.sdk.ui.sheet('File into your archive', body, { onClose: () => (shut = true) });
}

/** Check the file (the server decides what may leave the agent's folder), then open the sheet.
 *  Rejects with the refusal, so that the caller says it where the person asked. */
export async function sendSheet(ctx, ref, path, via = 'click', onFiled) {
  await ctx.loadStatus();
  const preview = await ctx.client.preview(ref, path, via);
  const meta = await ctx.client.meta().catch(() => ({}));
  open(ctx, ref, path, preview, meta, via, onFiled);
}
