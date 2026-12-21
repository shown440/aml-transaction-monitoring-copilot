/**
 * What has been reported and not answered.
 *
 * This is the one filing view that is a worklist rather than a record:
 * it answers "who do we chase today?", and everything on it is there
 * because the regulator has said nothing yet or has asked a question
 * nobody has closed out.
 *
 * `days_waiting` and `overdue` are the server's, not the browser's. Both
 * are measured against the deadline stored on the filing at transmission,
 * so changing the configured window does not retroactively move a
 * deadline that was already set — and a browser with a wrong clock does
 * not get to decide what is late.
 *
 * Sorted oldest-first by the server. The row at the top is the one that
 * has been waiting longest, which is the order somebody working through
 * the list actually wants.
 */

import { Alert, Card, Space, Statistic, Switch, Table, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useOutstandingFilings } from "@/features/filings/api/filings.queries";
import { FilingDetailDrawer } from "@/features/filings/components/FilingDetailDrawer";
import { AcknowledgementTag } from "@/features/filings/components/RegulatorAcknowledgementPanel";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { paths } from "@/shared/config/paths";
import type { OutstandingFiling } from "@/shared/types/domain";
import { formatCount, formatDateTime } from "@/shared/utils/format";
import { Link } from "react-router-dom";

export function OutstandingFilingsTab(): ReactNode {
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [openFilingId, setOpenFilingId] = useState<string | null>(null);
  const outstanding = useOutstandingFilings(overdueOnly);

  const columns: ColumnsType<OutstandingFiling> = [
    {
      title: "Reference",
      key: "filing_ref",
      width: 190,
      render: (_value, row) => (
        <Typography.Link
          className="font-mono"
          onClick={() => {
            setOpenFilingId(row.filing.id);
          }}
        >
          {row.filing.filing_ref}
        </Typography.Link>
      ),
    },
    {
      title: "Type",
      key: "filing_type",
      width: 80,
      render: (_value, row) => <Tag>{row.filing.filing_type.toUpperCase()}</Tag>,
    },
    {
      title: "Alert",
      key: "alert_id",
      width: 180,
      render: (_value, row) => (
        <Link className="font-mono" to={paths.alertDetail(row.filing.alert_id)}>
          {row.filing.alert_id}
        </Link>
      ),
    },
    {
      title: "State",
      key: "ack_state",
      width: 150,
      render: (_value, row) =>
        row.filing.ack_state === null ? (
          <span className="text-muted">—</span>
        ) : (
          <AcknowledgementTag state={row.filing.ack_state} label={row.filing.ack_state_label} />
        ),
    },
    {
      title: "Transmitted",
      key: "submitted_at",
      width: 180,
      render: (_value, row) => (
        <span className="text-muted">{formatDateTime(row.filing.submitted_at)}</span>
      ),
    },
    {
      title: "Response due",
      key: "ack_due_at",
      width: 180,
      render: (_value, row) => (
        <span className="text-muted">{formatDateTime(row.filing.ack_due_at)}</span>
      ),
    },
    {
      title: "Waiting",
      dataIndex: "days_waiting",
      width: 130,
      render: (days: number, row) =>
        row.overdue ? (
          <Tooltip title="Past the deadline recorded when this filing was transmitted.">
            <Tag color="red">{formatCount(days)} days — overdue</Tag>
          </Tooltip>
        ) : (
          <Tag color="blue">{formatCount(days)} days</Tag>
        ),
    },
  ];

  if (outstanding.isError) {
    return (
      <ErrorState
        error={outstanding.error}
        onRetry={() => {
          void outstanding.refetch();
        }}
      />
    );
  }

  const page = outstanding.data;

  return (
    <Space direction="vertical" size="middle" className="w-full">
      <Alert
        type="info"
        showIcon
        message="A filing that was sent and ignored looks exactly like one that was sent and accepted."
        description={
          "This list is the difference. Everything here was recorded as transmitted and has " +
          "either had no response at all or has an open query against it. A response is logged " +
          "from the filing itself, by a compliance officer."
        }
      />

      <Space size="large" wrap>
        <Card size="small">
          <Statistic title="Awaiting a response" value={page?.total ?? 0} />
        </Card>
        <Card size="small">
          <Statistic
            title="Past the deadline"
            value={page?.overdue ?? 0}
            // Spread rather than an `undefined` prop: `exactOptionalPropertyTypes`
            // treats "absent" and "present and undefined" as different things.
            {...((page?.overdue ?? 0) > 0 ? { valueStyle: { color: "#cf1322" } } : {})}
          />
        </Card>
        <Card size="small">
          <Space>
            <span>Overdue only</span>
            <Switch checked={overdueOnly} onChange={setOverdueOnly} />
          </Space>
        </Card>
      </Space>

      {outstanding.isPending ? (
        <TableSkeleton />
      ) : (
        <Table<OutstandingFiling>
          rowKey={(row) => row.filing.id}
          size="small"
          columns={columns}
          dataSource={[...(page?.filings ?? [])]}
          pagination={false}
          locale={{
            emptyText: overdueOnly
              ? "Nothing is past its deadline."
              : "Every transmitted filing has been answered.",
          }}
        />
      )}

      <FilingDetailDrawer
        filingId={openFilingId}
        onClose={() => {
          setOpenFilingId(null);
        }}
      />
    </Space>
  );
}
