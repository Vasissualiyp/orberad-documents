// The drags: a document onto an agent (opens the attach sheet, nothing moves before it), and a file
// of an agent onto "Send to the archive" (the server checks the path, then the send sheet).
import { h } from './dom.js';
import { errText } from './api.js';
import { attachSheet } from './attach.js';
import { decodeDrag, dropAction } from './docsdrag.js';
import { sendSheet } from './send.js';

export function registerDrags(ctx) {
  const { sdk } = ctx;
  sdk.points.contribute('core.drag_kinds', {
    id: 'doc',
    token: '@doc:',
    preview: (payload) => payload.label || `@doc:${payload.id}`,
  });
  sdk.points.contribute('core.drop_targets', {
    id: 'documents.attach',
    accepts: (kind) => kind === 'doc' && ctx.owner(),
    zone: '[data-ref]',
    drop(payload, at) {
      const act = dropAction(decodeDrag('doc', payload), { kind: 'agent', ref: at.ref });
      if (act) attachSheet(ctx, act.id, act.ref, 'click');
    },
  });
  sdk.points.contribute('core.drop_targets', {
    id: 'documents.send',
    // unknown until the status is there: the server refuses what it cannot take
    accepts: (kind) => kind === 'agent-file' && ctx.owner() && (!ctx.status || ctx.can('upload')),
    zone: '[data-dc-zone="archive"]',
    async drop(payload) {
      const act = dropAction(decodeDrag('agent-file', payload), { kind: 'archive' });
      if (!act) return;
      try {
        await sendSheet(ctx, act.ref, act.path, 'click');
      } catch (error) {
        ctx.toast(errText(error), { tone: 'error' });
      }
    },
  });
  // While a document is dragged, the agents that can take it: the page has no agent list beside
  // it. Their own attribute, so that no other target for agent cards takes the drop first.
  const give = h('div', { class: 'dc-give', dataset: { testid: 'docs-agents-float' } });
  sdk.points.contribute('core.drop_targets', {
    id: 'documents.give',
    accepts: (kind) => kind === 'doc' && ctx.owner(),
    zone: '[data-dc-agent]',
    drop(payload, at) {
      const zone = { kind: 'agent', ref: at.el.dataset.dcAgent };
      const act = dropAction(decodeDrag('doc', payload), zone);
      if (act) attachSheet(ctx, act.id, act.ref, 'click');
    },
  });
  ctx.offerAgents = () =>
    give.replaceChildren(
      h('span', { class: 'dc-give-label', text: 'Give to' }),
      ...ctx
        .agents()
        .map((c) =>
          h('div', { class: 'dc-target', dataset: { dcAgent: c.ref }, text: ctx.agentName(c.ref) }),
        ),
    );
  document.body.append(give);
  // shown by the style sheet while a file is dragged and the archive takes uploads
  document.body.append(
    h('div', {
      class: 'dc-float',
      dataset: { dcZone: 'archive', testid: 'docs-zone-float' },
      text: '▤ Send to the archive',
    }),
  );
}
