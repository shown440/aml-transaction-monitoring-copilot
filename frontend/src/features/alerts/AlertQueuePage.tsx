/**
 * The analyst queue.
 *
 * Filters live in the URL rather than component state, so a filtered
 * queue is a shareable link — "look at this" between an analyst and a
 * supervisor is a routine interaction, and it should not require
 * describing which dropdowns to set.
 *
 * Paging is server-side. An AML queue reaches tens of thousands of open
 * cases; fetching it all to filter in the browser is how a console
 * becomes unusable in its second month.
 */

import { ReloadOutlined, SearchOutlined } from "@ant-design/icons";
import { Button, Card, Checkbox, Input, Select, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType, TablePaginationConfig } from "antd/es/table";
import { useCallback, useMemo, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { paths } from "@/shared/config/paths";
import { useAlertQueue } from "@/features/alerts/api/alerts.queries";
import { useRuleCatalogue, useServiceMeta } from "@/shared/api/meta.queries";
import { ObligationBadges, RiskBadge, StatusBadge } from "@/shared/components/RiskBadge";
import { EmptyState, ErrorState, TableSkeleton } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import {
  ALERT_STATUSES,
  compareRiskLevel,
  RISK_LEVELS,
  type AlertStatus,
  type AlertSummary,
  type RiskLevel,
} from "@/shared/types/domain";
import { formatCount, formatDateTime, humanise } from "@/shared/utils/format";

export function AlertQueuePage(): ReactNode {
  const [searchParams, setSearchParams] = useSearchParams();
  const { data: catalogue } = useRuleCatalogue();
  const { data: meta } = useServiceMeta();

  // ── Filters, read from the URL ──
  const statuses = searchParams.getAll("status") as AlertStatus[];
  const riskLevels = searchParams.getAll("risk") as RiskLevel[];
  const ruleId = searchParams.get("rule") ?? undefined;
  const accountNo = searchParams.get("account") ?? undefined;
  const assignedToMe = searchParams.get("mine") === "1";
  const requiresStr = searchParams.get("str") === "1" ? true : undefined;
  const pageParam = Number.parseInt(searchParams.get("page") ?? "1", 10);
  // A malformed ?page= must not produce NaN and an empty table that
  // reads as "no alerts".
  const page = Number.isFinite(pageParam) && pageParam > 0 ? pageParam : 1;

  const updateParams = useCallback(
    (changes: Record<string, string | string[] | undefined>) => {
      const next = new URLSearchParams(searchParams);
      for (const [key, value] of Object.entries(changes)) {
        next.delete(key);
        if (Array.isArray(value)) {
          for (const item of value) next.append(key, item);
        } else if (value !== undefined && value !== "") {
          next.set(key, value);
        }
      }
      // Any filter change returns to page 1: staying on page 7 of a
      // narrower result set shows an empty table that looks like "no
      // alerts".
      if (!("page" in changes)) next.delete("page");
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const query = useAlertQueue({
    status: statuses.length > 0 ? statuses : undefined,
    riskLevel: riskLevels.length > 0 ? riskLevels : undefined,
    ruleId,
    accountNo,
    assignedToMe,
    requiresStr,
    page,
  });

  const regulator = meta?.branding.regulator_name ?? "the regulator";

  const columns = useMemo<ColumnsType<AlertSummary>>(
    () => [
      {
        title: "Alert",
        dataIndex: "alert_id",
        width: 160,
        fixed: "left",
        render: (alertId: string) => (
          <Link to={paths.alertDetail(alertId)} className="font-mono text-xs">
            {alertId}
          </Link>
        ),
      },
      {
        title: "Account",
        dataIndex: "account_no",
        width: 140,
        render: (account: string) => <span className="font-mono text-xs">{account}</span>,
      },
      {
        title: "Risk",
        dataIndex: "risk_level",
        width: 130,
        // Severity first, then score as the tie-break. Written out
        // rather than relying on `||` treating a 0 comparison as falsy.
        sorter: (left, right) => {
          const bySeverity = compareRiskLevel(left.risk_level, right.risk_level);
          return bySeverity === 0 ? left.total_score - right.total_score : bySeverity;
        },
        render: (_level: RiskLevel, row) => (
          <RiskBadge level={row.risk_level} score={row.total_score} />
        ),
      },
      {
        title: "Rules",
        dataIndex: "rule_ids",
        width: 190,
        render: (ruleIds: readonly string[]) => (
          <Space size={4} wrap>
            {ruleIds.map((id) => (
              <Tooltip
                key={id}
                title={catalogue?.rules.find((rule) => rule.rule_id === id)?.rule_name ?? id}
              >
                <Tag
                  style={{ margin: 0, cursor: "pointer" }}
                  onClick={() => {
                    updateParams({ rule: id });
                  }}
                >
                  {id}
                </Tag>
              </Tooltip>
            ))}
          </Space>
        ),
      },
      {
        title: "Obligation",
        key: "obligation",
        width: 120,
        render: (_value, row) => (
          <ObligationBadges
            requiresCtr={row.requires_ctr}
            requiresStr={row.requires_str}
            regulator={regulator}
          />
        ),
      },
      {
        title: "Status",
        dataIndex: "status",
        width: 140,
        render: (status: AlertStatus) => <StatusBadge status={status} />,
      },
      {
        title: "Txns",
        dataIndex: "txn_count",
        width: 80,
        align: "right",
        render: (count: number) => <span className="numeric-cell">{formatCount(count)}</span>,
      },
      {
        title: "Raised",
        dataIndex: "created_at",
        width: 170,
        sorter: (left, right) => left.created_at.localeCompare(right.created_at),
        render: (iso: string) => <span className="text-xs">{formatDateTime(iso)}</span>,
      },
    ],
    [catalogue, regulator, updateParams],
  );

  const pagination: TablePaginationConfig = {
    current: page,
    pageSize: query.data?.limit ?? features.tablePageSize,
    total: query.data?.total ?? 0,
    showSizeChanger: false,
    showTotal: (total, range) =>
      `${formatCount(range[0])}–${formatCount(range[1])} of ${formatCount(total)}`,
    onChange: (nextPage) => {
      updateParams({ page: String(nextPage) });
    },
  };

  return (
    <Card
      title="Alert queue"
      extra={
        <Button
          icon={<ReloadOutlined />}
          onClick={() => {
            void query.refetch();
          }}
          loading={query.isFetching}
        >
          Refresh
        </Button>
      }
    >
      <Space wrap className="mb-4 w-full">
        <Select<AlertStatus[]>
          mode="multiple"
          allowClear
          placeholder="Status"
          style={{ minWidth: 220 }}
          value={statuses}
          options={ALERT_STATUSES.map((status) => ({ value: status, label: humanise(status) }))}
          onChange={(value) => {
            updateParams({ status: value });
          }}
        />
        <Select<RiskLevel[]>
          mode="multiple"
          allowClear
          placeholder="Risk level"
          style={{ minWidth: 180 }}
          value={riskLevels}
          options={RISK_LEVELS.map((level) => ({ value: level, label: level.toUpperCase() }))}
          onChange={(value) => {
            updateParams({ risk: value });
          }}
        />
        <Select<string>
          allowClear
          placeholder="Rule"
          style={{ minWidth: 150 }}
          value={ruleId ?? null}
          options={(catalogue?.rules ?? []).map((rule) => ({
            value: rule.rule_id,
            label: `${rule.rule_id} · ${rule.rule_name}`,
          }))}
          onChange={(value) => {
            updateParams({ rule: value });
          }}
        />
        <Input
          allowClear
          placeholder="Account number"
          prefix={<SearchOutlined />}
          style={{ width: 200 }}
          defaultValue={accountNo}
          onPressEnter={(event) => {
            updateParams({ account: event.currentTarget.value });
          }}
        />
        <Checkbox
          checked={assignedToMe}
          onChange={(event) => {
            updateParams({ mine: event.target.checked ? "1" : undefined });
          }}
        >
          Assigned to me
        </Checkbox>
        <Checkbox
          checked={requiresStr === true}
          onChange={(event) => {
            updateParams({ str: event.target.checked ? "1" : undefined });
          }}
        >
          STR due
        </Checkbox>
      </Space>

      {query.isPending ? (
        <TableSkeleton />
      ) : query.isError ? (
        <ErrorState
          error={query.error}
          onRetry={() => {
            void query.refetch();
          }}
        />
      ) : (
        <Table<AlertSummary>
          rowKey="alert_id"
          dataSource={[...query.data.items]}
          columns={columns}
          pagination={pagination}
          loading={query.isFetching}
          scroll={{ x: 1180 }}
          size="middle"
          // Virtualised past the configured threshold, so a large page
          // stays responsive to scroll.
          virtual={query.data.items.length > features.tableVirtualThreshold}
          locale={{
            emptyText: (
              <EmptyState description="No alerts match these filters. Clear a filter, or run a synthetic screening to populate the queue." />
            ),
          }}
          rowClassName={(row) => (row.risk_level === "critical" ? "bg-risk-critical/5" : "")}
        />
      )}
    </Card>
  );
}
