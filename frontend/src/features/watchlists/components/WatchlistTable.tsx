/**
 * The lists the institution screens against.
 *
 * Two things this table is careful about.
 *
 * A list with `current_version` 0 is shown as **not screening**, not as
 * "version 0". It has been registered and never given any names, which is
 * a different state from an empty upload and reads differently to the
 * person deciding whether screening is actually running.
 *
 * The enabled switch does not flip optimistically. Switching a list off
 * stops names being screened, and showing it as off while the server is
 * still screening would be the one lie this screen must not tell.
 */

import { App, Button, Form, Input, Modal, Space, Switch, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useSetWatchlistEnabled } from "@/features/watchlists/api/watchlists.queries";
import {
  WATCHLIST_REASON_MAX_LENGTH,
  WATCHLIST_REASON_MIN_LENGTH,
} from "@/features/watchlists/constants/api-endpoints";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { rolesAtLeast, type Watchlist } from "@/shared/types/domain";
import { formatCount, formatDateTime, humanise } from "@/shared/utils/format";
import { validatedValues } from "@/shared/utils/forms";

interface WatchlistTableProps {
  readonly watchlists: readonly Watchlist[];
  readonly onVersions: (code: string) => void;
  readonly onUpload: (code: string) => void;
}

interface ToggleForm {
  readonly reason: string;
}

export function WatchlistTable({
  watchlists,
  onVersions,
  onUpload,
}: WatchlistTableProps): ReactNode {
  const [toggling, setToggling] = useState<Watchlist | null>(null);

  const columns: ColumnsType<Watchlist> = [
    {
      title: "Code",
      dataIndex: "code",
      width: 150,
      render: (code: string, row) => (
        <Space size={4} direction="vertical">
          <span className="font-mono font-semibold">{code}</span>
          <Tag style={{ margin: 0 }}>{humanise(row.source)}</Tag>
        </Space>
      ),
    },
    { title: "List", dataIndex: "name", width: 240 },
    {
      title: "In force",
      dataIndex: "current_version",
      width: 150,
      render: (version: number, row) =>
        version === 0 ? (
          <Tooltip title="Registered, but no version has been activated — this list screens nothing.">
            <Tag color="orange">not screening</Tag>
          </Tooltip>
        ) : (
          <Button
            type="link"
            size="small"
            onClick={() => {
              onVersions(row.code);
            }}
          >
            v{formatCount(version)}
          </Button>
        ),
    },
    {
      title: "Screening",
      dataIndex: "is_enabled",
      width: 120,
      align: "center",
      render: (enabled: boolean, row) => (
        <RoleGuard
          allowedRoles={rolesAtLeast("compliance_officer")}
          fallback={<Tag color={enabled ? "green" : "red"}>{enabled ? "on" : "off"}</Tag>}
        >
          <Switch
            // A switch in a table cell has no label element to borrow a
            // name from, so a screen reader announces "switch, on" and
            // nothing about which list it governs.
            aria-label={`${enabled ? "Disable" : "Enable"} the ${row.code} list`}
            checked={enabled}
            onChange={() => {
              setToggling(row);
            }}
          />
        </RoleGuard>
      ),
    },
    {
      title: "Updated",
      dataIndex: "updated_at",
      width: 180,
      render: (value: string) => <span className="text-muted">{formatDateTime(value)}</span>,
    },
    {
      title: "",
      key: "actions",
      width: 200,
      render: (_value, row) => (
        <Space size={4}>
          <Button
            size="small"
            onClick={() => {
              onVersions(row.code);
            }}
          >
            Versions
          </Button>
          <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
            <Button
              size="small"
              type="primary"
              onClick={() => {
                onUpload(row.code);
              }}
            >
              Upload
            </Button>
          </RoleGuard>
        </Space>
      ),
    },
  ];

  return (
    <>
      <Table<Watchlist>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={[...watchlists]}
        pagination={false}
      />
      <ToggleScreeningModal
        watchlist={toggling}
        onClose={() => {
          setToggling(null);
        }}
      />
    </>
  );
}

/**
 * Confirms switching a list in or out of screening, with the reason.
 *
 * The reason is required because "who switched this off" is answerable
 * from the audit log without it and "why" is not — and why is the
 * question an examiner asks about a list that stopped screening.
 */
function ToggleScreeningModal({
  watchlist,
  onClose,
}: {
  readonly watchlist: Watchlist | null;
  readonly onClose: () => void;
}): ReactNode {
  const [form] = Form.useForm<ToggleForm>();
  const { message } = App.useApp();
  const setEnabled = useSetWatchlistEnabled();

  if (watchlist === null) return null;
  const turningOff = watchlist.is_enabled;

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      await setEnabled.mutateAsync({
        code: watchlist.code,
        enabled: !watchlist.is_enabled,
        reason: values.reason,
      });
      message.success(
        turningOff
          ? `${watchlist.code} is no longer screened.`
          : `${watchlist.code} is being screened again.`,
      );
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The change was refused.");
    }
  };

  return (
    <Modal
      open
      title={turningOff ? `Stop screening ${watchlist.code}?` : `Screen ${watchlist.code} again?`}
      okText={turningOff ? "Stop screening" : "Resume screening"}
      okButtonProps={{ danger: turningOff, loading: setEnabled.isPending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
      destroyOnClose
    >
      <p className="text-muted mb-3">
        {turningOff
          ? "Every name on this list stops being compared from the next screening run. Alerts it already raised keep their evidence and can still name the version that raised them."
          : "Names on this list are compared again from the next screening run, including names nobody at this institution has reviewed yet."}
      </p>
      <Form form={form} layout="vertical" requiredMark>
        <Form.Item
          name="reason"
          label="Reason"
          rules={[
            { required: true, message: "A reason is required." },
            {
              min: WATCHLIST_REASON_MIN_LENGTH,
              message: `At least ${String(WATCHLIST_REASON_MIN_LENGTH)} characters.`,
            },
            { max: WATCHLIST_REASON_MAX_LENGTH, message: "That is too long to store." },
          ]}
        >
          <Input.TextArea rows={3} placeholder="Publisher feed suspended pending review" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
