/**
 * Auto-logout on inactivity, with a warning first.
 *
 * An unattended analyst console is an open alert queue showing named
 * customer data. The warning exists so someone mid-disposition can keep
 * their session rather than losing an unsaved rationale.
 *
 * Activity listeners are passive and the timer is reset by rescheduling
 * rather than re-rendering, so scrolling a long transaction table does
 * not cause React work on every frame.
 */

import { useEffect, useRef } from "react";

const ACTIVITY_EVENTS = [
  "mousedown",
  "keydown",
  "touchstart",
  "scroll",
  "visibilitychange",
] as const;

interface IdleTimerOptions {
  readonly timeoutMs: number;
  readonly warningMs: number;
  readonly onWarning: () => void;
  readonly onTimeout: () => void;
}

export function useIdleTimer({
  timeoutMs,
  warningMs,
  onWarning,
  onTimeout,
}: IdleTimerOptions): void {
  // Callbacks held in refs so changing one does not tear down and rebuild
  // every listener — which would reset the idle clock on each render.
  const onWarningRef = useRef(onWarning);
  const onTimeoutRef = useRef(onTimeout);
  onWarningRef.current = onWarning;
  onTimeoutRef.current = onTimeout;

  useEffect(() => {
    let warningTimer: number | undefined;
    let timeoutTimer: number | undefined;

    const schedule = (): void => {
      window.clearTimeout(warningTimer);
      window.clearTimeout(timeoutTimer);

      warningTimer = window.setTimeout(
        () => {
          onWarningRef.current();
        },
        Math.max(timeoutMs - warningMs, 0),
      );
      timeoutTimer = window.setTimeout(() => {
        onTimeoutRef.current();
      }, timeoutMs);
    };

    const onActivity = (): void => {
      // A background tab is not activity. Counting it would keep a
      // forgotten tab signed in indefinitely, which defeats the control.
      if (document.visibilityState === "hidden") return;
      schedule();
    };

    schedule();
    for (const event of ACTIVITY_EVENTS) {
      window.addEventListener(event, onActivity, { passive: true });
    }

    return () => {
      window.clearTimeout(warningTimer);
      window.clearTimeout(timeoutTimer);
      for (const event of ACTIVITY_EVENTS) {
        window.removeEventListener(event, onActivity);
      }
    };
  }, [timeoutMs, warningMs]);
}
