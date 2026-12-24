/**
 * One row per filing, with the action its state actually allows.
 *
 * The status tag is the honest version rather than the flattering one:
 * `approved` reads "approved, not sent", because an approved filing that
 * nobody transmitted is the failure mode this screen exists to make
 * visible. A deadline is missed by a document sitting in `approved`, not
 * by one sitting in `draft`.
 *
 * Every action is also gated server-side and by the database. The guards
 * here keep an analyst from pressing a button that was always going to
 * return a 403; they are not what stops them.
 */

import { Button, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { AcknowledgementTag } from "@/features/filings/components/RegulatorAcknowledgementPanel";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { paths } from "@/shared/config/paths";
import {
  rolesAtLeast,
  type AcknowledgementState,
  type Filing,
  type FilingStatus,
} from "@/shared/types/domain";
import { formatDateTime } from "@/shared/utils/format";

interface FilingTableProps {
  readonly filings: readonly Filing[];
  readonly total: number;
  readonly page: number;
  readonly pageSize: number;
  readonly onPage: (page: number) => void;
  readonly onOpen: (filingId: string) => void;
}

const STATUS_PRESENTATION: Record<
  FilingStatus,
  { readonly colour: string; readonly label: string; readonly help: string }
> = {
  draft: {
    colour: "default",
    label: "draft",
    help: "Being written. Nobody has been asked to sign it.",
  },
  pending_approval: {
    colour: "gold",
    label: "awaiting approval",
    help: "Waiting for a second person. The drafter cannot be that person.",
  },
  approved: {
    colour: "blue",
    label: "approved, not sent",
    help: "Signed off and still inside the building. This is the state a missed deadline looks like.",
  },
  submitted: {
    colour: "green",
    label: "submitted",
    help: "Somebody recorded having transmitted it on the regulator's own channel.",
  },
  rejected: {
    colour: "red",
    label: "rejected",
    help: "Sent back with a reason. A replacement can be drafted on the same alert.",
  },
};

export function FilingTable({
  filings,
  total,
  page,
  pageSize,
  onPage,
  onOpen,
}: FilingTableProps): ReactNode {
  const columns: ColumnsType<Filing> = [
    {
      title: "Reference",
      dataIndex: "filing_ref",
      width: 190,
      render: (reference: string, row) => (
        <Button
          type="link"
          size="small"
          className="px-0 font-mono"
          onClick={() => {
            onOpen(row.id);
          }}
        >
          {reference}
        </Button>
      ),
    },
    {
      title: "Type",
      dataIndex: "filing_type",
      width: 90,
      render: (value: string) => <Tag>{value.toUpperCase()}</Tag>,
    },
    {
      title: "Status",
      dataIndex: "status",
      width: 190,
      render: (value: FilingStatus) => {
        const presentation = STATUS_PRESENTATION[value];
        return (
          <Tooltip title={presentation.help}>
            <Tag color={presentation.colour}>{presentation.label}</Tag>
          </Tooltip>
        );
      },
    },
    {
      title: "Alert",
      dataIndex: "alert_id",
      width: 180,
      render: (alertId: string) => (
        <Link className="font-mono" to={paths.alertDetail(alertId)}>
          {alertId}
        </Link>
      ),
    },
    {
      title: "Drafted",
      dataIndex: "drafted_at",
      width: 180,
      render: (value: string) => <span className="text-muted">{formatDateTime(value)}</span>,
    },
    {
      // The regulator's side, which is not the filing's status: a
      // rejected filing still reads `submitted` in the column to the
      // left, because it was. Both facts are true and the row shows
      // both rather than letting the later one overwrite the earlier.
      title: "Regulator",
      dataIndex: "ack_state",
      width: 220,
      render: (value: AcknowledgementState | null, row) => {
        if (value === null) {
          return row.status === "submitted" ? (
            <Tooltip title="Transmitted before response tracking was recorded for this filing.">
              <Tag color="orange">not tracked</Tag>
            </Tooltip>
          ) : (
            <span className="text-muted">—</span>
          );
        }
        const late =
          row.is_outstanding &&
          row.ack_due_at !== null &&
          new Date(row.ack_due_at).getTime() < Date.now();
        return (
          <Space size={4} wrap>
            <AcknowledgementTag state={value} label={row.ack_state_label} />
            {late ? (
              <Tooltip
                title={`A response was expected by ${formatDateTime(row.ack_due_at)}. The deadline was fixed at transmission.`}
              >
                <Tag color="red">overdue</Tag>
              </Tooltip>
            ) : null}
            {row.regulator_ack_ref === null || row.regulator_ack_ref === "" ? null : (
              <span className="font-mono text-xs">{row.regulator_ack_ref}</span>
            )}
          </Space>
        );
      },
    },
    {
      title: "",
      key: "actions",
      width: 120,
      render: (_value, row) => (
        <Space size={4}>
          <Button
            size="small"
            onClick={() => {
              onOpen(row.id);
            }}
          >
            Open
          </Button>
          {row.status === "pending_approval" ? (
            <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
              <Button
                size="small"
                type="primary"
                onClick={() => {
                  onOpen(row.id);
                }}
              >
                Review
              </Button>
            </RoleGuard>
          ) : null}
        </Space>
      ),
    },
  ];

  return (
    <Table<Filing>
      rowKey="id"
      size="small"
      columns={columns}
      dataSource={[...filings]}
      pagination={{
        current: page,
        pageSize,
        total,
        showSizeChanger: false,
        onChange: onPage,
      }}
    />
  );
}
