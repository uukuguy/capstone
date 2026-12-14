/**
 * A view whose Shell bar is hidden (a host shows its own, or the view is inline): the AI mark and the notice that a
 * page started using a model have nowhere to show, so the Shell sends them to a declared host as `model_use` and
 * `model_notice` (with the Harness, they reach the app as `shell.event`). With no declared host, the notice shows in
 * the page area instead ({@link noticeInPage}).
 */

import { toHost } from './bridge.ts';
import { useShell } from './store.ts';
import { hostTakesUsage, modelNoticeMessage, modelUseMessage } from './usage.ts';

export { noticeInPage } from './usage.ts';

/** Starts forwarding; `barHidden` says whether the bar is hidden now. Returns the stop. */
export function startHostUsage(barHidden: () => boolean): () => void {
  return useShell.subscribe((state, before) => {
    const boot = state.boot;
    if (!boot || !hostTakesUsage(state, barHidden())) return;
    const used = state.sampleUsed[boot.id];
    if (used && used !== before.sampleUsed[boot.id]) toHost({ ...modelUseMessage(used), artifact: boot.url });
    const notice = modelNoticeMessage(before.usageNotice, state.usageNotice, boot.id);
    if (notice) toHost({ ...notice, artifact: boot.url });
  });
}
