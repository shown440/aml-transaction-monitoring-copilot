/**
 * Notification hooks. Every call this feature makes lives here.
 *
 * Two properties worth stating.
 *
 * **A test send is a mutation that changes no data.** It opens a real
 * connection to a real destination, so it cannot be a query: a query
 * would be retried on focus, deduplicated, and possibly fired twice on
 * mount, and each of those would send another message to somebody's
 * inbox. It does invalidate the channel list, because the attempt
 * updates the channel's own health summary.
 *
 * **Nothing here polls.** The outbox drains on the worker's own cycle,
 * and a table that refreshes itself every few seconds would make a
 * screen that is mostly read once look like a monitor. The refresh is a
 * button, and the gauge in Grafana is the monitor.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import { NOTIFICATION_ENDPOINTS } from "@/features/notifications/constants/api-endpoints";
import { apiClient } from "@/shared/api/client";
import type {
  ChannelTestResult,
  DeliveryStatus,
  NotificationChannel,
  NotificationChannelDraft,
  NotificationChannelPage,
  NotificationDelivery,
  NotificationEventCatalogue,
  NotificationOutboxPage,
} from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

export const notificationKeys = {
  all: ["notifications"] as const,
  events: () => [...notificationKeys.all, "events"] as const,
  channels: () => [...notificationKeys.all, "channels"] as const,
  outbox: () => [...notificationKeys.all, "outbox"] as const,
  outboxPage: (status: DeliveryStatus | "all", offset: number) =>
    [...notificationKeys.outbox(), status, offset] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

/**
 * The event vocabulary, from the server.
 *
 * Cached for the session: the list changes when the backend is deployed,
 * not while somebody has the screen open.
 */
export function useNotificationEvents(): UseQueryResult<NotificationEventCatalogue> {
  return useQuery({
    queryKey: notificationKeys.events(),
    queryFn: ({ signal }) =>
      apiClient.get<NotificationEventCatalogue>(NOTIFICATION_ENDPOINTS.events, { signal }),
    staleTime: Number.POSITIVE_INFINITY,
  });
}

export function useChannels(): UseQueryResult<NotificationChannelPage> {
  return useQuery({
    queryKey: notificationKeys.channels(),
    queryFn: ({ signal }) =>
      apiClient.get<NotificationChannelPage>(NOTIFICATION_ENDPOINTS.channels, { signal }),
  });
}

export function useOutbox(
  status: DeliveryStatus | undefined,
  offset: number,
  limit: number,
): UseQueryResult<NotificationOutboxPage> {
  return useQuery({
    queryKey: notificationKeys.outboxPage(status ?? "all", offset),
    queryFn: ({ signal }) =>
      apiClient.get<NotificationOutboxPage>(NOTIFICATION_ENDPOINTS.outbox, {
        signal,
        query: { status, offset, limit },
      }),
  });
}

// ── Mutations ────────────────────────────────────────────────────────

function useInvalidator(): (options?: { readonly outbox?: boolean }) => Promise<void> {
  const queryClient = useQueryClient();
  return async ({ outbox = false } = {}) => {
    await queryClient.invalidateQueries({ queryKey: notificationKeys.channels() });
    if (outbox) {
      await queryClient.invalidateQueries({ queryKey: notificationKeys.outbox() });
    }
  };
}

export function useCreateChannel(): UseMutationResult<
  NotificationChannel,
  Error,
  NotificationChannelDraft
> {
  const invalidate = useInvalidator();
  return useMutation({
    mutationFn: (draft) =>
      apiClient.post<NotificationChannel>(NOTIFICATION_ENDPOINTS.channels, draft),
    onSuccess: () => invalidate(),
  });
}

export function useUpdateChannel(): UseMutationResult<
  NotificationChannel,
  Error,
  { readonly channelId: string; readonly draft: NotificationChannelDraft }
> {
  const invalidate = useInvalidator();
  return useMutation({
    mutationFn: ({ channelId, draft }) =>
      apiClient.put<NotificationChannel>(NOTIFICATION_ENDPOINTS.channel(channelId), draft),
    onSuccess: () => invalidate(),
  });
}

export function useSetChannelEnabled(): UseMutationResult<
  NotificationChannel,
  Error,
  { readonly channelId: string; readonly enabled: boolean; readonly reason?: string }
> {
  const invalidate = useInvalidator();
  return useMutation({
    mutationFn: ({ channelId, enabled, reason = "" }) =>
      apiClient.post<NotificationChannel>(NOTIFICATION_ENDPOINTS.enable(channelId), {
        enabled,
        reason,
      }),
    // The outbox too: enabling a channel makes the deliveries it was
    // owed while disabled sendable again, and they are already in the
    // table the administrator is looking at.
    onSuccess: () => invalidate({ outbox: true }),
  });
}

export function useTestChannel(): UseMutationResult<ChannelTestResult, Error, string> {
  const invalidate = useInvalidator();
  return useMutation({
    mutationFn: (channelId) =>
      apiClient.post<ChannelTestResult>(NOTIFICATION_ENDPOINTS.test(channelId)),
    onSuccess: () => invalidate(),
  });
}

export function useRetryDelivery(): UseMutationResult<NotificationDelivery, Error, string> {
  const invalidate = useInvalidator();
  return useMutation({
    mutationFn: (deliveryId) =>
      apiClient.post<NotificationDelivery>(NOTIFICATION_ENDPOINTS.retry(deliveryId)),
    onSuccess: () => invalidate({ outbox: true }),
  });
}
