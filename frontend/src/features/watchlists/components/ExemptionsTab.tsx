/**
 * Discounted matches, and the second signature each one needs.
 *
 * Every row here is a name a screening rule would otherwise alert on. The
 * table shows the reason in full rather than truncating it, because the
 * reason is the only thing distinguishing a cleared false positive from a
 * suppressed true one.
 *
 * Approving is a compliance officer's act and never the requester's,
 * which the service refuses and a database constraint refuses again.
 * Revoking needs no second signature: it only ever puts a customer back
 * in scope, and making that wait would leave stale exemptions in place.
 */

import { App, Button, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";

import {
  useApproveExemption,
  useExemptions,
  useRevokeExemption,
} from "@/features/watchlists/api/watchlists.queries";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { EmptyState, ErrorState, TableSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type WatchlistExemption } from "@/shared/types/domain";
import { formatDateTime } from "@/shared/utils/format";

export function ExemptionsTab(): ReactNode {
  const exemptions = useExemptions();
  const approve = useApproveExemption();
  const revoke = useRevokeExemption();
  const { message, modal } = App.useApp();

  const decide = async (row: WatchlistExemption, action: "approve" | "revoke"): Promise<void> => {
    try {
      if (action === "approve") {
        await approve.mutateAsync({ exemptionId: row.id });
        message.success("Approved. This pairing stops alerting until the exemption expires.");
      } else {
        await revoke.mutateAsync({
          exemptionId: row.id,
          reason: "Revoked from the exemption register",
        });
        message.success("Revoked. The customer is back in scope from the next screening run.");
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The decision was refused.");
    }
  };

  const confirmRevoke = (row: WatchlistExemption): void => {
    modal.confirm({
      title: "Put this customer back in scope?",
      content: `${row.customer_id} will be compared against ${row.listed_name || row.entry_external_id} again from the next screening run.`,
      okText: "Revoke",
      okButtonProps: { danger: true },
      onOk: () => decide(row, "revoke"),
    });
  };

  const columns: ColumnsType<WatchlistExemption> = [
    {
      title: "Customer",
      dataIndex: "customer_id",
      width: 150,
      render: (value: string) => <span className="font-mono text-xs">{value}</span>,
    },
    {
      title: "Discounted against",
      key: "listed",
      width: 260,
      render: (_value, row) => (
        <Space size={2} direction="vertical">
          <span className="font-medium">{row.listed_name || "(name not recorded)"}</span>
          <span className="text-muted text-xs font-mono">
            {row.watchlist_code} · {row.entry_external_id}
          </span>
        </Space>
      ),
    },
    {
      title: "Reason",
      dataIndex: "reason",
      render: (reason: string) => <span className="text-xs">{reason}</span>,
    },
    {
      title: "State",
      dataIndex: "is_active",
      width: 150,
      render: (active: boolean, row) =>
        active ? (
          <Space size={2} direction="vertical">
            <Tag color="green" style={{ margin: 0 }}>
              in force
            </Tag>
            <span className="text-muted text-xs">
              until {row.expires_at === null ? "revoked" : formatDateTime(row.expires_at)}
            </span>
          </Space>
        ) : (
          <Tooltip title="Requested but not yet approved — the match is still alerting.">
            <Tag color="orange">awaiting approval</Tag>
          </Tooltip>
        ),
    },
    {
      title: "",
      key: "actions",
      width: 140,
      render: (_value, row) => (
        <RoleGuard
          allowedRoles={rolesAtLeast("compliance_officer")}
          fallback={<span className="text-muted text-xs">compliance decides</span>}
        >
          {row.is_active ? (
            <Button
              size="small"
              danger
              loading={revoke.isPending}
              onClick={() => {
                confirmRevoke(row);
              }}
            >
              Revoke
            </Button>
          ) : (
            <Button
              size="small"
              type="primary"
              loading={approve.isPending}
              onClick={() => {
                void decide(row, "approve");
              }}
            >
              Approve
            </Button>
          )}
        </RoleGuard>
      ),
    },
  ];

  if (exemptions.isPending) return <TableSkeleton rows={5} />;
  if (exemptions.isError) {
    return (
      <ErrorState
        error={exemptions.error}
        onRetry={() => {
          void exemptions.refetch();
        }}
      />
    );
  }
  if (exemptions.data.count === 0) {
    return (
      <EmptyState description="No match has been discounted. An analyst raises one of these from the name test or an alert, and a compliance officer accepts it; until then every scored match alerts." />
    );
  }

  return (
    <Table<WatchlistExemption>
      rowKey="id"
      size="small"
      columns={columns}
      dataSource={[...exemptions.data.exemptions]}
      pagination={false}
    />
  );
}
