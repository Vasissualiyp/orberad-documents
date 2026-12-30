// The button "From your archive…" beside the message box, and the record of the boxes that are
// open (a token or a file is put into the one of the agent).
import { h } from './dom.js';
import { pickerSheet } from './sheets.js';

export function mountComposer(ctx) {
  return (el, slot) => {
    if (!ctx.owner()) return { update() {}, destroy() {} };
    const mine = { el, ref: slot.ref, chat: slot.chat };
    ctx.boxes.add(mine);
    let button = null;
    let gone = false;
    ctx
      .loadStatus()
      .then((status) => {
        if (gone || !status.source) return; // without a source there is nothing to choose from
        button = h('button', {
          type: 'button',
          class: 'btn quiet icon-btn dcompose',
          'data-testid': 'documents-compose',
          'aria-label': 'From your archive…',
          title: 'From your archive…',
          onclick: () => pickerSheet(ctx, slot.ref),
        });
        button.append(ctx.sdk.ui.icon('file'));
        el.append(button);
      })
      .catch(() => {});
    return {
      update() {},
      destroy() {
        gone = true;
        ctx.boxes.delete(mine);
        button?.remove();
      },
    };
  };
}
