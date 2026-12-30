// Documents as a kind of item of the planner: pinned to groups there, opening this plugin's
// preview, with a "Docs" tab that shows this plugin's view.
import { previewSheet } from './sheets.js';

export function registerPlannerKind(ctx) {
  const { sdk } = ctx;
  try {
    sdk.points.items('planner.item_kinds');
  } catch {
    return; // no planner here
  }
  sdk.points.contribute('planner.item_kinds', {
    kind: 'doc',
    label: 'Document',
    glyph: '▤',
    token: '@doc:',
    canStart: false,
    open: (id) => previewSheet(ctx, id),
    tab: {
      id: 'documents',
      title: 'Docs',
      order: 40,
      load: () => import('./docsview.js').then((m) => m.createDocuments(ctx)),
    },
  });
}
