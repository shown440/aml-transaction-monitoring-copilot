/**
 * The configured destinations, and the controls that change them.
 *
 * The switch does not flip optimistically, for the same reason the
 * watchlist switch does not: showing a channel as enabled while the
 * server has it disabled would mean the screen claims a critical alert
 * will escalate when it will not.
 *
 * Disabling asks for a reason and enabling does not. That looks backwards
 * until you ask who is harmed by each: enabling adds a recipient, while
 * disabling means an alert reaches nobody at this destination — and "why
 * did nothing escalate on the 14th?" needs an answer in the record.
 */

import { App, Button, Form, Input, Modal, Space, Switch, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import {
  useChannels,
  useNotificationEvents,
  useSetChannelEnabled,
  useTestChannel,
} from "@/features/notifications/api/notifications.queries";
import { ChannelFormModal } from "@/features/notifications/components/ChannelFormModal";
import {
  DISABLE_REASON_MAX_LENGTH,
  DISABLE_REASON_MIN_LENGTH,
} from "@/features/notifications/constants/api-endpoints";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type NotificationChannel } from "@/shared/types/domain";
import { formatCount, formatDateTime } from "@/shared/utils/format";
import { validatedValues } from "@/shared/utils/forms";

interface DisableForm {
  readonly reason: string;
}

export function ChannelsTab(): ReactNode {
  const { message } = App.useApp();
  const channels = useChannels();
  const events = useNotificationEvents();
  const setEnabled = useSetChannelEnabled();
  const test = useTestChannel();

  const [editing, setEditing] = useState<NotificationChannel | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [disabling, setDisabling] = useState<NotificationChannel | null>(null);
  const [disableForm] = Form.useForm<DisableForm>();

  const labelFor = (event: string): string =>
    events.data?.events.find((option) => option.event === event)?.label ?? event;

  const runTest = async (channel: NotificationChannel): Promise<void> => {
    const result = await test.mutateAsync(channel.id);
    // A failed test is reported as a warning, not an error: the request
    // did exactly what was asked, and the failure is the answer.
    message[result.delivered ? "success" : "warning"](
      result.delivered
        ? `${channel.name} accepted the test — ${result.detail}`
        : `${channel.name} did not accept the test — ${result.detail}`,
    );
  };

  const confirmDisable = async (): Promise<void> => {
    const values = await validatedValues(disableForm);
    if (values === null || disabling === null) {
      return;
    }
    await setEnabled.mutateAsync({
      channelId: disabling.id,
      enabled: false,
      reason: values.reason,
    });
    message.success(`${disabling.name} will no longer be notified.`);
    setDisabling(null);
  };

  const columns: ColumnsType<NotificationChannel> = [
    {
      title: "Destination",
      dataIndex: "name",
      width: 220,
      render: (name: string, row) => (
        <Space direction="vertical" size={2}>
          <span className="font-semibold">{name}</span>
          <Space size={4}>
            <Tag style={{ margin: 0 }}>{row.kind === "webhook" ? "Webhook" : "Email"}</Tag>
            {(row.has_secret || row.has_password) && (
              <Tooltip title="A credential is stored, encrypted. The API never returns it.">
                <Tag color="blue" style={{ margin: 0 }}>
                  secret stored
                </Tag>
              </Tooltip>
            )}
          </Space>
        </Space>
      ),
    },
    {
      title: "Sends to",
      key: "target",
      width: 240,
      render: (_, row) => (
        <span className="font-mono text-xs break-all">
          {row.kind === "webhook"
            ? (row.config.url ?? "—")
            : [
                row.config.host ?? "",
                ":",
                formatCount(row.config.port),
                " → ",
                formatCount((row.config.recipients ?? []).length),
                " recipient(s)",
              ].join("")}
        </span>
      ),
    },
    {
      title: "Notifies about",
      dataIndex: "events",
      render: (subscribed: readonly string[]) => (
        <Space size={[4, 4]} wrap>
          {subscribed.map((event) => (
            <Tag key={event} style={{ margin: 0 }}>
              {labelFor(event)}
            </Tag>
          ))}
        </Space>
      ),
    },
    {
      title: "Last attempt",
      key: "health",
      width: 200,
      render: (_, row) => {
        if (row.last_error !== "") {
          return (
            <Space direction="vertical" size={0}>
              <span className="text-xs text-red-600">{row.last_error}</span>
              <span className="text-xs text-slate-500">{formatDateTime(row.last_failure_at)}</span>
            </Space>
          );
        }
        if (row.last_success_at !== null) {
          return (
            <span className="text-xs text-slate-600">
              delivered {formatDateTime(row.last_success_at)}
            </span>
          );
        }
        return <span className="text-xs text-slate-400">never used</span>;
      },
    },
    {
      title: "Enabled",
      dataIndex: "enabled",
      width: 110,
      render: (enabled: boolean, row) => (
        <RoleGuard
          allowedRoles={rolesAtLeast("admin")}
          fallback={<Tag color={enabled ? "green" : "default"}>{enabled ? "on" : "off"}</Tag>}
        >
          <Switch
            aria-label={`${enabled ? "Disable" : "Enable"} the ${row.name} destination`}
            checked={enabled}
            loading={setEnabled.isPending}
            onChange={(next) => {
              if (next) {
                void setEnabled
                  .mutateAsync({ channelId: row.id, enabled: true })
                  .then(() => message.success(`${row.name} will now be notified.`));
                return;
              }
              setDisabling(row);
            }}
          />
        </RoleGuard>
      ),
    },
    {
      title: "",
      key: "actions",
      width: 170,
      render: (_, row) => (
        <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
          <Space size={4}>
            <Button
              size="small"
              loading={test.isPending && test.variables === row.id}
              onClick={() => {
                void runTest(row);
              }}
            >
              Send a test
            </Button>
            <Button
              size="small"
              type="link"
              onClick={() => {
                setEditing(row);
                setFormOpen(true);
              }}
            >
              Edit
            </Button>
          </Space>
        </RoleGuard>
      ),
    },
  ];

  if (channels.isPending) {
    return <TableSkeleton />;
  }
  if (channels.isError) {
    return <ErrorState error={channels.error} onRetry={() => void channels.refetch()} />;
  }

  const enabledCount = channels.data.channels.filter((channel) => channel.enabled).length;

  return (
    <Space direction="vertical" size="middle" className="w-full">
      <div className="flex items-start justify-between gap-4">
        <p className="max-w-3xl text-sm text-slate-600">
          {enabledCount === 0
            ? "No destination is enabled, so nothing is escalated to anybody: a critical alert, an approved filing and a staged rule change all wait for somebody to open this console."
            : `${formatCount(enabledCount)} destination${
                enabledCount === 1 ? "" : "s"
              } receiving notifications. Every message is a pointer — the event, what it happened to, and a link — and carries no customer, account or amount detail.`}
        </p>
        <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
          <Button
            type="primary"
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
          >
            Add a destination
          </Button>
        </RoleGuard>
      </div>

      <Table<NotificationChannel>
        rowKey="id"
        columns={columns}
        dataSource={[...channels.data.channels]}
        pagination={false}
        size="small"
        locale={{ emptyText: "No destination configured yet." }}
      />

      <ChannelFormModal
        open={formOpen}
        channel={editing}
        onClose={() => {
          setFormOpen(false);
        }}
        onSaved={(saved, created) => {
          message.success(
            created
              ? `${saved.name} saved, switched off. Send a test, then enable it.`
              : `${saved.name} updated.`,
          );
        }}
      />

      <Modal
        open={disabling !== null}
        title={`Stop notifying ${disabling?.name ?? ""}`}
        okText="Stop notifying"
        okButtonProps={{ danger: true }}
        onOk={() => {
          void confirmDisable();
        }}
        onCancel={() => {
          setDisabling(null);
        }}
        confirmLoading={setEnabled.isPending}
        destroyOnClose
      >
        <p className="mb-3 text-sm text-slate-600">
          While this destination is off, nothing reaches it — including a CRITICAL alert. The reason
          is stored on the audit trail.
        </p>
        <Form form={disableForm} layout="vertical">
          <Form.Item
            name="reason"
            label="Why"
            rules={[
              {
                required: true,
                min: DISABLE_REASON_MIN_LENGTH,
                max: DISABLE_REASON_MAX_LENGTH,
                message: `At least ${String(DISABLE_REASON_MIN_LENGTH)} characters.`,
              },
            ]}
          >
            <Input.TextArea rows={3} placeholder="Receiver decommissioned in the SOC migration" />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
