// The attach sheet: what goes where, the file too, a message to send with it. Nothing moves before
// the person presses a button of this sheet.
import { button, h, load, save } from './dom.js';
import { errText } from './api.js';
import { attachBody, forcedFile } from './docsdrag.js';

const NO_TEXT = 'This document has no text; only a model that reads images or PDFs can use it.';

/** The name of a chip in the message box: the title, not the file's id name. */
function chipName(title, file) {
  const ext = /\.[A-Za-z0-9]+$/.exec(file.rel)?.[0] || '';
  return `${title.slice(0, 60)}${ext}`;
}

/** After the files are there: the message with them, or the chips and the token in an open box. */
async function handOver(ctx, ref, doc, done, message, via) {
  const name = ctx.agentName(ref);
  const files = done.files.map((f) => ({ ...f, name: chipName(doc.title, f) }));
  const count = `${files.length} file${files.length === 1 ? '' : 's'}`;
  const box = ctx.box(ref);
  if (message) {
    try {
      await ctx.client.message(ref, message, done.files, via);
      ctx.toast(`Gave ${count} to ${name} and sent the message`);
      return;
    } catch (error) {
      // the document is given either way: keep the files and the words where they can be sent
      box?.chat.attach(files);
      box?.chat.insert(message, { focus: false });
      ctx.toast(`Gave ${count} to ${name}, but the message was not sent. ${errText(error)}`, {
        tone: 'error',
      });
      return;
    }
  }
  if (box) {
    box.chat.attach(files);
    box.chat.insert(done.token, { focus: false }); // core sets it apart with spaces
  }
  ctx.toast(`Gave ${count} to ${name}`);
}

/** Everything of the sheet once the document is known. */
function form(ctx, doc, ref, via, close) {
  const forced = forcedFile(doc);
  const canFile = ctx.can('file');
  const file = h('input', {
    type: 'checkbox',
    checked: canFile && (forced || load('withFile', false) === true),
    disabled: forced || !canFile,
    'data-testid': 'attach-file',
  });
  const message = h('textarea', {
    rows: '2',
    'aria-label': 'Message to send with it',
    placeholder: 'Message to send with it',
    'data-testid': 'attach-message',
  });
  const why = h('p', { class: 'derr', role: 'alert', hidden: true });
  const attach = button('Attach', () => go(''), {
    class: 'primary',
    'data-testid': 'attach-ok',
  });
  const andSend = button('Attach and send', () => go(message.value.trim()), {
    disabled: true,
    'data-testid': 'attach-send',
  });
  message.addEventListener('input', () => (andSend.disabled = !message.value.trim()));
  async function go(text) {
    attach.disabled = andSend.disabled = true;
    why.hidden = true;
    if (!forced && canFile) save('withFile', file.checked);
    try {
      const done = await ctx.client.attach(doc.id, attachBody(ref, file.checked), via);
      close();
      await handOver(ctx, ref, doc, done, text, via);
    } catch (error) {
      why.textContent = errText(error);
      why.hidden = false;
      attach.disabled = false;
      andSend.disabled = !message.value.trim();
    }
  }
  return [
    h('p', {
      'data-testid': 'attach-what',
      text: `#${doc.id} ${doc.title} goes into the folder of ${ctx.agentName(ref)} (.orberad/uploads/) ${forced ? 'as the file' : 'as text'}.`,
    }),
    canFile &&
      h(
        'label',
        { class: 'check' },
        file,
        h('span', { text: forced ? 'The file' : 'Also the file' }),
      ),
    forced && h('p', { class: 'muted', text: NO_TEXT }),
    message,
    why,
    h('div', { class: 'sheet-actions dactions' }, button('Cancel', close), attach, andSend),
  ];
}

export function attachSheet(ctx, id, ref, via = 'click') {
  const body = h(
    'div',
    { class: 'dform', 'data-testid': 'attach-sheet' },
    h('p', { class: 'muted', text: 'Loading…' }),
  );
  const sheet = ctx.sdk.ui.sheet('Give document to agent', body);
  const fill = async () => {
    try {
      await ctx.loadStatus();
      const answer = await ctx.client.doc(id);
      if (!answer.doc) throw new Error(answer.why || 'no document source is set');
      body.replaceChildren(...form(ctx, answer.doc, ref, via, sheet.close).filter(Boolean));
    } catch (error) {
      body.replaceChildren(
        h('p', { class: 'derr', text: errText(error) }),
        button('Try again', fill, { class: 'dretry' }),
      );
    }
  };
  fill();
}
