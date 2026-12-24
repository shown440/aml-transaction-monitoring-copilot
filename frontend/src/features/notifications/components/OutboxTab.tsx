/**
 * What the system owed, what it sent, and what it gave up on.
 *
 * The column that matters is **status**, and the three values are not
 * equal in weight. `pending` is ordinary. `delivered` is the expected
 * end. `dead` means somebody was meant to be told about a compliance
 * event and was not — so it is red, it is the default filter nobody has
 * to discover, and it is the only state with a button.
 *
 * Retrying resets the attempt counter rather than continuing it: a retry
 * is an act taken after somebody fixed the receiver, and starting it one
 * attempt from death would make the fix look as though it had not
 * worked.
 */

import { App, Button, Segmented, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import {
  useChannels,
  useOutbox,
  useRetryDelivery,
} from "@/features/notifications/api/notifications.queries";
import { OUTBOX_PAGE_SIZE } from "@/features/notifications/constants/api-endpoints";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import {
  rolesAtLeast,
  type DeliveryStatus,
  type NotificationDelivery,
} from "@/shared/types/domain";
import { formatCount, formatDateTime, humanise } from "@/shared/utils/format";

type Filter = DeliveryStatus | "all";

const STATUS_COLOUR: Record<DeliveryStatus, string> = {
  pending: "blue",
  delivered: "green",
  dead: "red",
};

export function OutboxTab(): ReactNode {
  const { message } = App.useApp();
  const [filter, setFilter] = useState<Filter>("all");
  const [page, setPage] = useState(1);
  const offset = (page - 1) * OUTBOX_PAGE_SIZE;

  const outbox = useOutbox(filter === "all" ? undefined : filter, offset, OUTBOX_PAGE_SIZE);
  const channels = useChannels();
  const retry = useRetryDelivery();

  const channelName = (channelId: string): string =>
    channels.data?.channels.find((channel) => channel.id === channelId)?.name ?? channelId;

  const columns: ColumnsType<NotificationDelivery> = [
    {
      title: "Event",
      dataIndex: "event",
      width: 200,
      render: (event: string, row) => (
        <Space direction="vertical" size={0}>
          <span className="font-mono text-xs">{event}</span>
          <span className="text-xs text-slate-500">
            {humanise(row.entity_type)} {row.entity_id}
          </span>
        </Space>
      ),
    },
    {
      title: "Destination",
      dataIndex: "channel_id",
      width: 180,
      render: (channelId: string) => channelName(channelId),
    },
    {
      title: "Status",
      dataIndex: "status",
      width: 130,
      render: (status: DeliveryStatus, row) => (
        <Space direction="vertical" size={2}>
          <Tag color={STATUS_COLOUR[status]} style={{ margin: 0 }}>
            {status}
          </Tag>
          <span className="text-xs text-slate-500">
            {formatCount(row.attempts)} attempt{row.attempts === 1 ? "" : "s"}
          </span>
        </Space>
      ),
    },
    {
      title: "When",
      key: "when",
      width: 200,
      render: (_, row) =>
        row.status === "delivered" ? (
          <span className="text-xs text-slate-600">
            delivered {formatDateTime(row.delivered_at)}
          </span>
        ) : (
          <Tooltip title="When this delivery next becomes due">
            <span className="text-xs text-slate-600">
              due {formatDateTime(row.next_attempt_at)}
            </span>
          </Tooltip>
        ),
    },
    {
      title: "Last error",
      dataIndex: "last_error",
      render: (error: string) =>
        error === "" ? (
          <span className="text-xs text-slate-400">—</span>
        ) : (
          <span className="text-xs text-red-600">{error}</span>
        ),
    },
    {
      title: "",
      key: "actions",
      width: 110,
      render: (_, row) =>
        row.status === "dead" ? (
          <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
            <Button
              size="small"
              loading={retry.isPending && retry.variables === row.id}
              onClick={() => {
                void retry.mutateAsync(row.id).then(() => {
                  message.success("Queued again, with a fresh attempt budget.");
                });
              }}
            >
              Retry
            </Button>
          </RoleGuard>
        ) : null,
    },
  ];

  if (outbox.isPending) {
    return <TableSkeleton />;
  }
  if (outbox.isError) {
    return <ErrorState error={outbox.error} onRetry={() => void outbox.refetch()} />;
  }

  const counts = outbox.data.counts;
  const depth = (status: DeliveryStatus): number => counts[status] ?? 0;
  const dead = depth("dead");

  return (
    <Space direction="vertical" size="middle" className="w-full">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-3xl text-sm text-slate-600">
          Every notification is written in the same transaction as the change it describes, so
          nothing here describes something that did not happen.{" "}
          {dead > 0
            ? `${formatCount(dead)} gave up after every attempt — somebody was not told.`
            : "Nothing has been given up on."}
        </p>
        <Segmented<Filter>
          value={filter}
          onChange={(next) => {
            setFilter(next);
            setPage(1);
          }}
          options={[
            { value: "all", label: `All (${formatCount(outbox.data.total)})` },
            { value: "pending", label: `Queued (${formatCount(depth("pending"))})` },
            { value: "delivered", label: `Delivered (${formatCount(depth("delivered"))})` },
            { value: "dead", label: `Undelivered (${formatCount(dead)})` },
          ]}
        />
      </div>

      <Table<NotificationDelivery>
        rowKey="id"
        columns={columns}
        dataSource={[...outbox.data.deliveries]}
        size="small"
        pagination={{
          current: page,
          pageSize: OUTBOX_PAGE_SIZE,
          total: outbox.data.total,
          showSizeChanger: false,
          onChange: setPage,
        }}
        locale={{ emptyText: "Nothing in the outbox." }}
      />
    </Space>
  );
}
