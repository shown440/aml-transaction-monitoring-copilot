/**
 * Date, text and label formatting.
 *
 * All timestamps arrive as UTC ISO-8601 and are rendered in the
 * configured display timezone. The conversion happens only here: the
 * backend computes every window and threshold in UTC, and a date
 * formatted somewhere else by local time is how two screens end up
 * disagreeing about which day a transaction fell on.
 */

import dayjs from "dayjs";
import timezone from "dayjs/plugin/timezone";
import relativeTime from "dayjs/plugin/relativeTime";
import utc from "dayjs/plugin/utc";

import { locale } from "@/shared/config/environment";

dayjs.extend(utc);
dayjs.extend(timezone);
dayjs.extend(relativeTime);

/** `14 Jun 2026` in the display timezone. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dayjs.utc(iso).tz(locale.timezone).format(locale.dateFormat);
}

/** `14 Jun 2026, 09:32` in the display timezone. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dayjs.utc(iso).tz(locale.timezone).format(locale.dateTimeFormat);
}

/** `3 hours ago`. For recency, never for a filing. */
export function formatRelative(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dayjs.utc(iso).fromNow();
}

/** Full precision with the offset, for an audit trail. */
export function formatAuditTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dayjs.utc(iso).tz(locale.timezone).format("YYYY-MM-DD HH:mm:ss.SSS Z");
}

/** `in_review` → `In Review`. For any enum value without a custom label. */
export function humanise(value: string | null | undefined): string {
  if (!value) return "—";
  return value
    .split("_")
    .map((word) => {
      const first = word.charAt(0);
      return first === "" ? word : first.toUpperCase() + word.slice(1);
    })
    .join(" ");
}

/** Shorten a hash for display, keeping both ends so it stays comparable. */
export function truncateHash(hash: string | null | undefined, visible = 8): string {
  if (!hash) return "—";
  if (hash.length <= visible * 2) return hash;
  return `${hash.slice(0, visible)}…${hash.slice(-visible)}`;
}

/** `0.9524` → `95.2%`. Returns `—` for null, which means "not measured". */
export function formatPercent(value: number | null | undefined, decimals = 1): string {
  if (value === null || value === undefined) return "—";
  return `${String((value * 100).toFixed(decimals))}%`;
}

/** Thousands-separated integer. For counts, not money. */
export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return value.toLocaleString("en-US");
}

/** `1234.5` ms → `1.2s`; `45.6` ms → `46ms`. */
export function formatDuration(milliseconds: number | null | undefined): string {
  if (milliseconds === null || milliseconds === undefined) return "—";
  if (milliseconds < 1000) return `${String(Math.round(milliseconds))}ms`;
  return `${(milliseconds / 1000).toFixed(1)}s`;
}

/** ISO-3166 alpha-2 → a flag emoji, for a compact country column. */
export function countryFlag(code: string | null | undefined): string {
  if (!code || code.length !== 2) return "";
  const base = 0x1f1e6;
  const upper = code.toUpperCase();
  return String.fromCodePoint(
    base + (upper.charCodeAt(0) - 65),
    base + (upper.charCodeAt(1) - 65),
  );
}

/**
 * `5242880` → `5.0 MB`. Binary units, because the limits they describe
 * are binary: the attachment cap is `5 * 1024 * 1024`, and showing it as
 * "5.2 MB" would put a different number on the screen from the one in the
 * rejection message.
 */
export function formatBytes(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (value < 1024) return `${String(value)} B`;
  const units = ["KB", "MB", "GB"] as const;
  let size = value / 1024;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${size.toFixed(1)} ${units[unit] ?? "GB"}`;
}
