/**
 * One rule's proposals, or the reason it has none.
 *
 * Rendered inside the performance table's expanded row, because a
 * proposal is meaningless without the counts it came from — showing them
 * in two places would invite somebody to read the number without the
 * denominator.
 *
 * Three things this panel refuses to imply:
 *
 * * that the effect figures are a forecast — every sentence is in the
 *   past tense of alerts already judged;
 * * that applying is a single-signature act — a proposal that reduces
 *   detection is labelled as needing a second person *before* the button
 *   is pressed, not in the response afterwards;
 * * that "no proposal" means "nothing to see" — the refusal is written
 *   out as a sentence with its figures.
 */

import { Alert, Button, Card, Descriptions, Space, Statistic, Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import {
  describeEffect,
  describeRefusal,
  formatParameter,
} from "@/features/tuning/components/tuning-presentation";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { rolesAtLeast, type RuleTuningReview, type TuningProposal } from "@/shared/types/domain";

export interface ProposalPanelProps {
  readonly review: RuleTuningReview;
  /** Undefined until a recommendation has been generated and stored. */
  readonly onApply: ((recommendationId: string) => void) | undefined;
  readonly onDismiss: ((recommendationId: string) => void) | undefined;
}

export function ProposalPanel({ review, onApply, onDismiss }: ProposalPanelProps): ReactNode {
  if (review.proposals.length === 0) {
    return (
      <Space direction="vertical" size="small" className="w-full">
        {review.no_proposal.map((refusal, index) => (
          <Alert
            key={`${refusal.parameter ?? "rule"}-${String(index)}`}
            type="info"
            showIcon
            message={
              refusal.parameter === null
                ? "No proposal for this rule"
                : `No proposal for ${refusal.parameter}`
            }
            description={describeRefusal(refusal)}
          />
        ))}
      </Space>
    );
  }

  const recommendationId = review.open_recommendation_id;

  return (
    <Space direction="vertical" size="middle" className="w-full">
      {review.proposals.map((proposal) => (
        <ProposalCard key={proposal.parameter} proposal={proposal} />
      ))}

      {recommendationId === null ? (
        <Alert
          type="warning"
          showIcon
          message="Not yet stored as a recommendation"
          description={
            "This proposal is computed from the dispositions recorded so far. " +
            "Generate recommendations to store it with its evidence before anybody acts on it."
          }
        />
      ) : (
        <Space wrap>
          <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
            <Button
              type="primary"
              onClick={() => {
                onApply?.(recommendationId);
              }}
            >
              Apply through rule administration
            </Button>
          </RoleGuard>
          <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
            <Button
              onClick={() => {
                onDismiss?.(recommendationId);
              }}
            >
              Dismiss, with a reason
            </Button>
          </RoleGuard>
        </Space>
      )}
    </Space>
  );
}

function ProposalCard({ proposal }: { proposal: TuningProposal }): ReactNode {
  const wouldNotExist = proposal.alerts_that_would_not_exist.length;

  return (
    <Card
      size="small"
      title={
        <Space>
          <span>{proposal.label}</span>
          <span className="font-mono text-xs text-slate-500">{proposal.parameter}</span>
          {proposal.reduces_detection ? (
            <Tooltip title="Fewer alerts means less detection, so a second person must approve it.">
              <Tag color="warning" style={{ margin: 0 }}>
                reduces detection
              </Tag>
            </Tooltip>
          ) : (
            <Tag color="success" style={{ margin: 0 }}>
              increases detection
            </Tag>
          )}
        </Space>
      }
    >
      <Space size="large" wrap className="mb-3">
        <Statistic
          title="In force now"
          value={formatParameter(proposal.current, proposal.kind)}
          valueStyle={{ fontSize: 18 }}
        />
        <Statistic
          title="Proposed"
          value={formatParameter(proposal.proposed, proposal.kind)}
          valueStyle={{ fontSize: 18, fontWeight: 600 }}
        />
      </Space>

      <Alert
        type="success"
        showIcon
        className="mb-3"
        message="No confirmed detection is given up"
        description={describeEffect(
          proposal.hits_excluded,
          wouldNotExist,
          proposal.true_positives_retained,
        )}
      />

      <Descriptions size="small" column={1} bordered>
        <Descriptions.Item label="Figure compared">
          {proposal.basis.observed === "" ? proposal.basis.evidence_key : proposal.basis.observed}
        </Descriptions.Item>
        <Descriptions.Item label="Confirmed false positives">
          {proposal.basis.false_positives_considered} carrying this figure
        </Descriptions.Item>
        <Descriptions.Item label="Confirmed true positives">
          {proposal.basis.true_positives_considered} carrying this figure
        </Descriptions.Item>
      </Descriptions>
    </Card>
  );
}
