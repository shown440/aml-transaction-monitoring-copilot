/**
 * The pre-activation check report, as an administrator reads it.
 *
 * A rule written in code arrives with a hand-written test suite stating
 * what it is supposed to do. A rule defined through this form cannot:
 * nobody can synthesise intent. What the server generates instead is
 * everything that follows mechanically from the template's declared
 * parameters — the shared invariants, the boundary assertions — plus a
 * backtest showing what the rule would actually have done.
 *
 * The split shown here is honest about that. Conformance and boundary
 * checks prove the definition is coherent and reproducible; only the
 * backtest speaks to whether it is the rule the administrator meant, and
 * it answers that by reporting a flag rate rather than by passing.
 */

import { Alert, Collapse, Descriptions, Space, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";

import type { CheckOutcome, CheckReport } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

const CATEGORY_LABEL: Record<CheckOutcome["category"], string> = {
  conformance: "Conformance",
  boundary: "Boundary",
  backtest: "Backtest",
};

const columns: ColumnsType<CheckOutcome> = [
  {
    title: "",
    dataIndex: "passed",
    width: 90,
    render: (passed: boolean) => (
      <Tag color={passed ? "success" : "error"} style={{ margin: 0 }}>
        {passed ? "Pass" : "Fail"}
      </Tag>
    ),
  },
  {
    title: "Category",
    dataIndex: "category",
    width: 120,
    render: (category: CheckOutcome["category"]) => (
      <Tag style={{ margin: 0 }}>{CATEGORY_LABEL[category]}</Tag>
    ),
  },
  { title: "Check", dataIndex: "name" },
  {
    title: "Detail",
    dataIndex: "detail",
    render: (detail: string) => <span className="text-xs text-slate">{detail}</span>,
  },
];

export function CheckReportPanel({ report }: { readonly report: CheckReport }): ReactNode {
  const backtest = report.backtest;
  const failures = report.outcomes.filter((outcome) => !outcome.passed);

  return (
    <div className="flex flex-col gap-3">
      {report.passed ? (
        <Alert
          type="success"
          showIcon
          message="Checks passed"
          description="The definition resolves, its evidence is reproducible and hashable, and its boundaries behave. What this does not prove is that it is the right rule — read the backtest below for that."
        />
      ) : (
        <Alert
          type="error"
          showIcon
          message={`${String(failures.length)} check${failures.length === 1 ? "" : "s"} failed`}
          description="A rule cannot go live until these pass. The report is stored either way, so the refusal stays on the record."
        />
      )}

      {backtest.accounts_screened > 0 && (
        <Descriptions
          size="small"
          bordered
          column={{ xs: 1, sm: 2, lg: 4 }}
          items={[
            {
              key: "flagged",
              label: "Accounts flagged",
              children: (
                <span className="numeric-cell">
                  {backtest.accounts_flagged} / {backtest.accounts_screened}
                </span>
              ),
            },
            {
              key: "rate",
              label: "Flag rate",
              children: <span className="numeric-cell">{backtest.flag_rate_pct}%</span>,
            },
            {
              key: "hits",
              label: "Hits",
              children: <span className="numeric-cell">{backtest.hits_total}</span>,
            },
            {
              key: "txns",
              label: "Transactions",
              children: <span className="numeric-cell">{backtest.transactions_screened}</span>,
            },
          ]}
        />
      )}

      {Number(backtest.flag_rate_pct) > 25 && (
        <Alert
          type="warning"
          showIcon
          message="This rule fires on a quarter of the portfolio"
          description="Not an error, and not blocked — but a rule at this rate is an alarm nobody will read. Consider whether the threshold is where you meant it."
        />
      )}

      <Collapse
        size="small"
        items={[
          {
            key: "outcomes",
            label: `All checks (${String(report.outcomes.length)})`,
            children: (
              <Table<CheckOutcome>
                rowKey={(row) => `${row.category}:${row.name}`}
                dataSource={[...report.outcomes]}
                columns={columns}
                pagination={false}
                size="small"
              />
            ),
          },
          ...(backtest.samples.length > 0
            ? [
                {
                  key: "samples",
                  label: `Sample hits (${String(backtest.samples.length)})`,
                  children: (
                    <Space direction="vertical" size="small" className="w-full">
                      {backtest.samples.map((sample) => (
                        <div key={sample.account_no} className="text-xs">
                          <span className="font-mono font-semibold">{sample.account_no}</span>
                          <span className="ml-2 text-slate">
                            {String(sample.hits)} hit{sample.hits === 1 ? "" : "s"}
                          </span>
                          <Descriptions
                            size="small"
                            column={1}
                            items={Object.entries(sample.evidence).map(([key, value]) => ({
                              key,
                              label: humanise(key),
                              children: (
                                <span className="numeric-cell text-xs">
                                  {typeof value === "object"
                                    ? JSON.stringify(value)
                                    : String(value)}
                                </span>
                              ),
                            }))}
                          />
                        </div>
                      ))}
                    </Space>
                  ),
                },
              ]
            : []),
        ]}
      />
    </div>
  );
}
