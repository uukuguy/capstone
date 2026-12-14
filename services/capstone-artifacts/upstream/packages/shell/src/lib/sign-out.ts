/**
 * Signing out of a site: the model keys the account kept in this browser are forgotten first, whatever the host then
 * answers (a failed or slow request leaves no key behind), then the host's sign-out is asked and the page goes on.
 */

import { signOutTarget } from './cloud.ts';

/** What {@link signOutSteps} does each step with (the Shell's own in the page, fakes in tests). */
export interface SignOutSteps {
  /** Forgets the account's model keys in this browser. */
  forgetKeys(account: string): Promise<void> | void;
  fetch(url: string, init: RequestInit): Promise<Response>;
  /** Access's logout address when the host named none (`auth.me`). */
  accessLogout(): Promise<string | null>;
  /** Goes to an address, or loads the page again with `null`. */
  go(target: string | null): void;
  failed(message: string): void;
}

export async function signOutSteps(signOutUrl: string, account: string | undefined, steps: SignOutSteps): Promise<void> {
  if (account) {
    try {
      await steps.forgetKeys(account);
    } catch {
      /* the storage itself failed: the sign-out still goes on */
    }
  }
  try {
    const response = await steps.fetch(signOutUrl, { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json', accept: 'application/json' }, body: '{}' });
    // Already signed out counts as done.
    if (!response.ok && response.status !== 401) throw new Error(`HTTP ${response.status}`);
    steps.go(signOutTarget(await response.json().catch(() => null)) ?? (await steps.accessLogout()));
  } catch (error) {
    steps.failed(error instanceof Error ? error.message : String(error));
  }
}
