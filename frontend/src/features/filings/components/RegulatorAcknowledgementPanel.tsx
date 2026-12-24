/**
 * What the regulator said back, and whether they have said anything.
 *
 * This panel exists because the rest of the filing workflow ends at
 * "transmitted", and a filing that was sent and ignored looks exactly
 * like a filing that was sent and accepted. Three things follow from
 * that, and all three are visible here.
 *
 * **The regulator's side is a separate axis.** Nothing in this panel
 * changes `filing.status`. A rejected filing was still submitted, and
 * rewriting its status to say otherwise would lose the fact that it
 * reached them. `ack_state` is its own column for that reason.
 *
 * **The thread is append-only.** A query followed later by an
 * acknowledgement is two entries, not an overwrite, because that is what
 * the regulator actually sent — and the first entry is the explanation
 * for why the second took three weeks.
 *
 * **Their date is not our date.** `received_at` is the date on the letter
 * and is typed in by whoever logs it; `recorded_at` is when the console
 * learned of it. The panel shows both, and a wide gap between them is a
 * control weakness of its own kind rather than a display quirk.
 */

import { Alert, Button, Descriptions, Empty, Space, Tag, Timeline, Typography } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { useAcknowledgements } from "@/features/filings/api/filings.queries";
import { AcknowledgementModal } from "@/features/filings/components/AcknowledgementModal";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, PanelSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type AcknowledgementState, type Filing } from "@/shared/types/domain";
import { formatDateTime, formatRelative } from "@/shared/utils/format";

/**
 * One colour per state, named here rather than inline.
 *
 * `queried` is deliberately not red: a regulator asking a question is a
 * normal part of the process and an analyst should not read it as a
 * refusal. Only `rejected` is red, and only `acknowledged` is green.
 */
const STATE_COLOUR: Record<AcknowledgementState, string> = {
  awaiting: "blue",
  acknowledged: "green",
  queried: "orange",
  rejected: "red",
};

export function AcknowledgementTag({ state, label }: AcknowledgementTagProps): ReactNode {
  return <Tag color={STATE_COLOUR[state]}>{label ?? state}</Tag>;
}

interface AcknowledgementTagProps {
  readonly state: AcknowledgementState;
  /** The server's wording, which is the wording the API documents. */
  readonly label?: string | null | undefined;
}

interface RegulatorAcknowledgementPanelProps {
  readonly filing: Filing;
}

export function RegulatorAcknowledgementPanel({
  filing,
}: RegulatorAcknowledgementPanelProps): ReactNode {
  const [recording, setRecording] = useState(false);
  // Only fetched once something has been sent: before transmission there
  // is no thread to show and the request would be a guaranteed empty one
  // on every drawer open.
  const thread = useAcknowledgements(filing.submitted_at === null ? undefined : filing.id);

  if (filing.submitted_at === null) {
    return (
      <div>
        <Typography.Title level={5}>Regulator response</Typography.Title>
        <Alert
          type="info"
          showIcon
          message="Nothing has been sent yet."
          description="A response can only be logged against a filing that has been recorded as transmitted."
        />
      </div>
    );
  }

  const overdue =
    filing.is_outstanding &&
    filing.ack_due_at !== null &&
    new Date(filing.ack_due_at).getTime() < Date.now();

  return (
    <div>
      <Space className="mb-3 w-full justify-between" align="start">
        <Typography.Title level={5} className="!mb-0">
          Regulator response
        </Typography.Title>
        <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
          <Button
            type="primary"
            onClick={() => {
              setRecording(true);
            }}
          >
            Record response
          </Button>
        </RoleGuard>
      </Space>

      {overdue ? (
        <Alert
          type="warning"
          showIcon
          className="mb-3"
          message="No response within the agreed window."
          description={`A response was expected by ${formatDateTime(filing.ack_due_at)}. The deadline was fixed when the filing was transmitted, so a later change to the configured window does not move it.`}
        />
      ) : null}

      <Descriptions size="small" column={2} bordered className="mb-3">
        <Descriptions.Item label="State">
          {filing.ack_state === null ? (
            <span className="text-muted">—</span>
          ) : (
            <AcknowledgementTag state={filing.ack_state} label={filing.ack_state_label} />
          )}
        </Descriptions.Item>
        <Descriptions.Item label="Response due">
          {filing.ack_due_at === null ? "—" : formatDateTime(filing.ack_due_at)}
        </Descriptions.Item>
        <Descriptions.Item label="Transmitted">
          {formatDateTime(filing.submitted_at)}
        </Descriptions.Item>
        <Descriptions.Item label="Acknowledged">
          {filing.acknowledged_at === null ? "—" : formatDateTime(filing.acknowledged_at)}
        </Descriptions.Item>
      </Descriptions>

      {thread.isError ? (
        <ErrorState
          error={thread.error}
          onRetry={() => {
            void thread.refetch();
          }}
        />
      ) : thread.isPending ? (
        <PanelSkeleton />
      ) : thread.data.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="Nothing has come back from the regulator yet."
        />
      ) : (
        <Timeline
          items={thread.data.map((entry) => ({
            color: STATE_COLOUR[entry.state],
            children: (
              <Space direction="vertical" size={2} className="w-full">
                <Space size="small" wrap>
                  <AcknowledgementTag state={entry.state} label={entry.state_label} />
                  <span className="text-muted text-xs">
                    received {formatDateTime(entry.received_at)}
                  </span>
                  {entry.reference === null || entry.reference === "" ? null : (
                    <span className="font-mono text-xs">{entry.reference}</span>
                  )}
                </Space>
                {entry.note === "" ? null : (
                  <Typography.Paragraph className="!mb-0 whitespace-pre-wrap">
                    {entry.note}
                  </Typography.Paragraph>
                )}
                {/* Their date against ours. Shown on every entry, not only
                    on the late ones, so the usual gap is visible too and a
                    reader has something to compare the outlier against. */}
                <span className="text-muted text-xs">
                  logged {formatRelative(entry.recorded_at)} by {entry.recorded_by}
                </span>
              </Space>
            ),
          }))}
        />
      )}

      <AcknowledgementModal
        filing={filing}
        open={recording}
        onClose={() => {
          setRecording(false);
        }}
      />
    </div>
  );
}
