// What every part of the plugin's page gets: the client, the status, names of agents and the
// message boxes of open chats. One per page load.
import { createClient } from './api.js';

export function makeCtx(sdk) {
  const ctx = { sdk, client: createClient(sdk), status: null, boxes: new Set() };
  ctx.owner = () => sdk.state.get().session?.role === 'owner';
  let asked = null;
  /** The status answer, asked once; `fresh` asks again. A failed call is not kept. */
  ctx.loadStatus = (fresh = false) => {
    if (fresh || !asked) {
      asked = ctx.client.status().then((found) => {
        ctx.status = found;
        document.body.toggleAttribute('data-documents-upload', can(ctx, 'upload'));
        return found;
      });
      asked.catch(() => (asked = null));
    }
    return asked;
  };
  ctx.can = (cap) => can(ctx, cap);
  ctx.toast = (text, opts) => sdk.ui.toast(text, opts);
  ctx.card = (ref) => sdk.state.get().fleet?.cards?.[ref] || null;
  /** The name of an agent, never its ref. */
  ctx.agentName = (ref) => agentName(ctx.card(ref));
  /** Agents that can take files: no subagents, none that ended or is on a machine that is away. */
  ctx.agents = () =>
    Object.values(sdk.state.get().fleet?.cards || {}).filter(
      (c) => !c.sub && c.state !== 'dead' && !c.host_stale,
    );
  /** The open message box of this agent that is seen, if any. */
  ctx.box = (ref) => [...ctx.boxes].filter((b) => (!ref || b.ref === ref) && seen(b)).pop();
  return ctx;
}
// core's words for a person; its SDK does not offer them to plugins
const WORDS = {
  working: 'Working',
  needs_permission: 'Needs permission',
  waiting_input: 'Waiting for you',
  done: 'Done',
  idle: 'Idle',
  error: 'Error',
  limited: 'Limited',
  background: 'Background work',
};
export const stateLabel = (card) => WORDS[card?.word] || '';
export const agentName = (card) => card?.name || card?.title || card?.sid || 'an ended agent';
const can = (ctx, cap) => !!ctx.status?.caps?.includes(cap);
const seen = (box) => box.el.isConnected && box.el.getClientRects().length > 0;
