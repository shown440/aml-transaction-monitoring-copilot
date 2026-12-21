/**
 * Ad-hoc screening: paste a batch, run it, read the verdict.
 *
 * The two routes the API separates are separate buttons here, because the
 * difference is the whole architectural claim:
 *
 * - **Rules only** runs the engine with no model, no network and no
 *   writes. Deterministic, repeatable, and the thing to run twice in
 *   front of anyone who suspects an LLM is deciding the outcome.
 * - **Full pipeline** ingests, screens, optionally stores the run and
 *   drafts narratives for the serious alerts.
 *
 * Narrating and persisting are off by default. A screen that quietly
 * wrote cases into a shared queue every time somebody experimented with a
 * batch would make the queue untrustworthy.
 */

import { ExperimentOutlined, PlayCircleOutlined, ThunderboltOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Checkbox, Input, Space, Tooltip, Typography } from "antd";
import { useMemo, useState, type ReactNode } from "react";

import { useScreenFullPipeline, useScreenRulesOnly } from "@/features/screening/api/screening.queries";
import { ScreeningResultPanel } from "@/features/screening/components/ScreeningResultPanel";
import { MAX_PASTED_TRANSACTIONS } from "@/features/screening/constants/api-endpoints";
import { parseBatch } from "@/features/screening/validators/screening.validators";
import { ErrorState } from "@/shared/components/states";
import type { ScreenedAlert, ScreeningResult } from "@/shared/types/domain";
import { formatCount } from "@/shared/utils/format";

/** A small, valid batch, so the screen is usable without hunting for one. */
const SAMPLE_BATCH = `[
  {
    "txn_id": "TXN0000000001",
    "account_no": "0012345678901",
    "customer_id": "CUS0000001",
    "occurred_at": "2026-01-05T10:15:00Z",
    "amount": "1200000.00",
    "txn_type": "cash_deposit",
    "channel": "branch",
    "narration": "Counter deposit"
  },
  {
    "txn_id": "TXN0000000002",
    "account_no": "0012345678901",
    "customer_id": "CUS0000001",
    "occurred_at": "2026-01-05T15:40:00Z",
    "amount": "900000.00",
    "txn_type": "cash_deposit",
    "channel": "branch",
    "narration": "Counter deposit"
  }
]`;

/**
 * A round trip, for the two rules that read the counterparty graph.
 *
 * Three legs in time order, each naming the account on the other side,
 * returning to where the money started a few per cent light. R011 reports
 * it as a cycle; nothing in the per-account rules can see it, which is the
 * whole argument for the graph.
 */
const SAMPLE_NETWORK_BATCH = `[
    {
      "txn_id": "TXN0000000101",
      "account_no": "0012345678901",
      "customer_id": "CUS5678901",
      "occurred_at": "2026-01-02T09:00:00Z",
      "amount": "900000.00",
      "txn_type": "transfer_out",
      "counterparty_account_no": "0099887766001",
      "channel": "online",
      "narration": "Fund transfer"
    },
    {
      "txn_id": "TXN0000000102",
      "account_no": "0099887766001",
      "customer_id": "CUS7766001",
      "occurred_at": "2026-01-03T11:30:00Z",
      "amount": "880000.00",
      "txn_type": "transfer_out",
      "counterparty_account_no": "0055443322002",
      "channel": "online",
      "narration": "Fund transfer"
    },
    {
      "txn_id": "TXN0000000103",
      "account_no": "0055443322002",
      "customer_id": "CUS3322002",
      "occurred_at": "2026-01-04T16:45:00Z",
      "amount": "870000.00",
      "txn_type": "transfer_out",
      "counterparty_account_no": "0012345678901",
      "channel": "online",
      "narration": "Fund transfer"
    }
  ]`;

const SAMPLES = {
  "Cash deposits": SAMPLE_BATCH,
  "Circular transfers": SAMPLE_NETWORK_BATCH,
} as const;

export function ScreeningPage(): ReactNode {
  const [batchText, setBatchText] = useState<string>(SAMPLE_BATCH);
  const [shouldNarrate, setShouldNarrate] = useState(false);
  const [shouldPersist, setShouldPersist] = useState(false);
  const [alerts, setAlerts] = useState<readonly ScreenedAlert[] | null>(null);
  const [run, setRun] = useState<ScreeningResult | null>(null);
  const [wasPersisted, setWasPersisted] = useState(false);
  const [failure, setFailure] = useState<Error | null>(null);

  const rulesOnly = useScreenRulesOnly();
  const fullPipeline = useScreenFullPipeline();
  const isRunning = rulesOnly.isPending || fullPipeline.isPending;

  // Re-parsed as the text changes, so the transaction count and any
  // problem are visible before a button is pressed rather than after a
  // round trip. Memoised because parsing a large paste is not free.
  const parsed = useMemo(() => parseBatch(batchText), [batchText]);
  const canRun = parsed.error === null && !isRunning;

  const handleRulesOnly = async (): Promise<void> => {
    setFailure(null);
    try {
      const result = await rulesOnly.mutateAsync({ transactions: parsed.transactions });
      setAlerts(result);
      setRun(null);
      setWasPersisted(false);
    } catch (error) {
      setFailure(error instanceof Error ? error : new Error("The run failed."));
    }
  };

  const handleFullRun = async (): Promise<void> => {
    setFailure(null);
    try {
      const result = await fullPipeline.mutateAsync({
        transactions: parsed.transactions,
        narrate: shouldNarrate,
        persist: shouldPersist,
      });
      setAlerts(result.alerts);
      setRun(result);
      setWasPersisted(shouldPersist);
    } catch (error) {
      setFailure(error instanceof Error ? error : new Error("The run failed."));
    }
  };

  return (
    <Space direction="vertical" size="middle" className="w-full">
      <Card title="Screen a batch">
        <Typography.Paragraph type="secondary" className="text-xs">
          Paste a JSON array of transactions. Amounts travel as quoted decimal strings —
          a JSON number is a float, and a threshold at exactly ten lakh must not depend
          on which side of a rounding error it lands. Up to{" "}
          {formatCount(MAX_PASTED_TRANSACTIONS)} transactions here; larger batches go
          through the API.
        </Typography.Paragraph>

        <Space wrap className="mb-3">
          <Typography.Text type="secondary" className="text-xs">
            Load a sample:
          </Typography.Text>
          {Object.entries(SAMPLES).map(([label, sample]) => (
            <Button
              key={label}
              size="small"
              disabled={isRunning}
              onClick={() => {
                setBatchText(sample);
              }}
            >
              {label}
            </Button>
          ))}
        </Space>

        <Input.TextArea
          value={batchText}
          onChange={(event) => {
            setBatchText(event.target.value);
          }}
          rows={12}
          spellCheck={false}
          aria-label="Transaction batch as JSON"
          className="font-mono"
          style={{ fontSize: 12 }}
          disabled={isRunning}
        />

        {parsed.error !== null ? (
          <Alert type="warning" showIcon className="mt-3" message={parsed.error} />
        ) : (
          <div className="mt-3 text-xs text-slate">
            {formatCount(parsed.transactions.length)} transactions ready.
          </div>
        )}

        <Space wrap className="mt-4">
          <Tooltip title="Rule engine only: no model, no network, no writes. Deterministic.">
            <Button
              type="primary"
              icon={<ThunderboltOutlined />}
              loading={rulesOnly.isPending}
              disabled={!canRun}
              onClick={() => {
                void handleRulesOnly();
              }}
            >
              Run rules only
            </Button>
          </Tooltip>

          <Tooltip title="Ingest, screen, then narrate and store if those are ticked.">
            <Button
              icon={<PlayCircleOutlined />}
              loading={fullPipeline.isPending}
              disabled={!canRun}
              onClick={() => {
                void handleFullRun();
              }}
            >
              Run full pipeline
            </Button>
          </Tooltip>

          <Checkbox
            checked={shouldNarrate}
            disabled={isRunning}
            onChange={(event) => {
              setShouldNarrate(event.target.checked);
            }}
          >
            Draft narratives
          </Checkbox>

          <Checkbox
            checked={shouldPersist}
            disabled={isRunning}
            onChange={(event) => {
              setShouldPersist(event.target.checked);
            }}
          >
            Store the run
          </Checkbox>
        </Space>

        {shouldPersist ? (
          <Alert
            type="info"
            showIcon
            className="mt-3"
            message="Stored alerts appear in the queue for every analyst, and the run is recorded in the audit trail."
          />
        ) : null}
      </Card>

      {failure !== null ? (
        <ErrorState
          error={failure}
          onRetry={() => {
            setFailure(null);
          }}
        />
      ) : null}

      {alerts !== null ? (
        <Card
          title={
            <Space>
              <ExperimentOutlined />
              <span>
                {run === null ? "Deterministic result" : "Pipeline result"} ·{" "}
                {formatCount(alerts.length)} alerts
              </span>
            </Space>
          }
        >
          <ScreeningResultPanel
            alerts={alerts}
            run={run}
            wasPersisted={wasPersisted}
            transactionCount={parsed.transactions.length}
          />
        </Card>
      ) : null}
    </Space>
  );
}
