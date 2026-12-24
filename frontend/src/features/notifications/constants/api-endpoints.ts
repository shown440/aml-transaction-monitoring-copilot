/**
 * Every URL the notifications feature calls, relative to the versioned prefix.
 *
 * Note what is absent: no delete. A channel is the record of who was told
 * and where, so it is disabled rather than removed, and the backend has
 * no endpoint to remove one — the outbox rows reference it with
 * `ON DELETE RESTRICT`, which makes that a property of the schema rather
 * than a habit of this file.
 */

const BASE = "/notifications";

export const NOTIFICATION_ENDPOINTS = {
  /** The subscribable events, with their labels. */
  events: `${BASE}/events`,
  channels: `${BASE}/channels`,
  channel: (channelId: string) => `${BASE}/channels/${channelId}`,
  enable: (channelId: string) => `${BASE}/channels/${channelId}/enable`,
  test: (channelId: string) => `${BASE}/channels/${channelId}/test`,
  outbox: `${BASE}/outbox`,
  retry: (deliveryId: string) => `${BASE}/outbox/${deliveryId}/retry`,
} as const;

/**
 * Disabling a channel needs a reason of at least ten characters, because
 * it stops notifications reaching that destination entirely. Enabling
 * needs none: it adds a recipient rather than removing one.
 */
export const DISABLE_REASON_MIN_LENGTH = 10;
export const DISABLE_REASON_MAX_LENGTH = 500;

/** Default page size for the outbox table. */
export const OUTBOX_PAGE_SIZE = 20;
