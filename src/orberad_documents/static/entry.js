// Documents in the browser: the page, the chat tab, the button by the message box, the card badge,
// the drags, the keys and the planner's item kind.
import { mountComposer } from './composer.js';
import { makeCtx } from './context.js';
import { mountTab } from './chattab.js';
import { registerDrags } from './drop.js';
import { registerPlannerKind } from './plannerkind.js';

// What the keys do on the page: id, key, label.
export const COMMANDS = [
  ['search', '/', 'Search documents'],
  ['down', 'j', 'Next document'],
  ['up', 'k', 'Previous document'],
  ['left', 'h', 'Document to the left'],
  ['right', 'l', 'Document to the right'],
  ['open', 'Enter', 'Preview the document'],
  ['attach', 'a', 'Give the document to an agent'],
  ['view', 't', 'Grid or list'],
  ['refresh', 'r', 'Load again'],
];

export function register(sdk) {
  const ctx = makeCtx(sdk);
  sdk.points.contribute('core.pages', {
    id: 'documents',
    title: 'Documents',
    icon: 'file',
    key: 'g D',
    route: '/app/x/documents',
    section: 'plugins',
    ownHeader: true,
    gate: (session) => session.role === 'owner',
    load: () => import('./docsview.js').then((m) => m.createDocuments(ctx)),
  });
  sdk.points.contribute('core.chat_slots', {
    id: 'documents.tab',
    place: 'tab',
    title: 'Documents',
    mount: mountTab(ctx),
  });
  sdk.points.contribute('core.chat_slots', {
    id: 'documents.attach',
    place: 'composer-action',
    mount: mountComposer(ctx),
  });
  sdk.points.contribute('core.badges', { id: 'documents', place: 'card', render: badge });
  registerDrags(ctx);
  for (const [id, key, label] of COMMANDS)
    sdk.points.contribute('core.commands', {
      id: `documents.${id}`,
      label,
      keys: [key],
      scope: 'page:documents',
      group: 'Documents',
      when: () => !!ctx.shown?.el.isConnected,
      run: () => ctx.shown?.run(key),
    });
  registerPlannerKind(ctx);
  sdk.events.on('x.documents.links', () => ctx.loadStatus(true).catch(() => {}));
}

function badge(card) {
  const n = card.x?.documents?.n;
  if (!n) return null;
  return {
    glyph: '▤',
    text: String(n),
    tone: 'info',
    label: `${n} document${n === 1 ? '' : 's'} given to this agent`,
  };
}
