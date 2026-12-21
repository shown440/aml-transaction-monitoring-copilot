/**
 * Every state one rule has been in, with the window it was in force.
 *
 * This is the screen an examiner is shown. Each entry carries the
 * validity interval, who changed it, why, who approved it, and the check
 * report from the time — which is what makes "these were the thresholds
 * in March" a statement with evidence behind it rather than an assertion
 * somebody has to be trusted on.
 *
 * It is also what keeps deterministic replay honest: screening March's
 * data resolves March's version, so retuning a rule today cannot
 * retroactively change a verdict it already produced.
 */

import { Alert, Descriptions, Drawer, Empty, Grid, Tag, Timeline, Typography } from "antd";
import type { ReactNode } from "react";

import { useRuleVersions } from "@/features/rules/api/rules.queries";
import { CheckReportPanel } from "@/features/rules/components/CheckReportPanel";
import { ErrorState, PanelSkeleton } from "@/shared/components/states";
import type { RuleVersion } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

interface RuleVersionsDrawerProps {
  readonly ruleId: string | undefined;
  readonly onClose: () => void;
}

export function RuleVersionsDrawer({ ruleId, onClose }: RuleVersionsDrawerProps): ReactNode {
  const query = useRuleVersions(ruleId);

  return (
    <Drawer
      open={ruleId !== undefined}
      onClose={onClose}
      width={760}
      title={ruleId === undefined ? "Version history" : `${ruleId} — version history`}
      destroyOnClose
    >
      {query.isPending && <PanelSkeleton />}
      {query.isError && (
        <ErrorState
          error={query.error}
          onRetry={() => {
            void query.refetch();
          }}
        />
      )}
      {query.isSuccess && query.data.versions.length === 0 && (
        <Empty description="No versions recorded." />
      )}
      {query.isSuccess && query.data.versions.length > 0 && (
        <div className="flex flex-col gap-4">
          <Alert
            type="info"
            showIcon
            message="Intervals are half-open"
            description="Each version is in force from its start up to, but not including, the next one's. So no instant falls into two versions, and replaying an alert resolves exactly one — the property the determinism claim rests on."
          />
          <Timeline
            items={query.data.versions.map((version) => ({
              color: version.valid_to === null ? "green" : "gray",
              children: <VersionEntry version={version} />,
            }))}
          />
        </div>
      )}
    </Drawer>
  );
}

function VersionEntry({ version }: { readonly version: RuleVersion }): ReactNode {
  // Resolved here rather than handed to antd as a responsive object: a field
  // below declares a full-width span, and that span has to agree with the
  // column count or antd clamps it and logs "Sum of column `span` in a line
  // not match `column`" — which is what a one-column phone layout does to a
  // field asking for two.
  const screens = Grid.useBreakpoint();
  const columns = screens.md === true ? 2 : 1;

  const parameters = (version.snapshot.parameters ?? {}) as Record<string, unknown>;
  const enabled = version.snapshot.is_enabled !== false;

  return (
    <div className="flex flex-col gap-2 pb-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold">Version {version.version}</span>
        {version.valid_to === null ? (
          <Tag color="success" style={{ margin: 0 }}>
            In force
          </Tag>
        ) : (
          <Tag style={{ margin: 0 }}>Superseded</Tag>
        )}
        {!enabled && (
          <Tag color="warning" style={{ margin: 0 }}>
            Disabled
          </Tag>
        )}
      </div>

      <Descriptions
        size="small"
        bordered
        column={columns}
        items={[
          {
            key: "from",
            label: "In force from",
            children: <span className="numeric-cell text-xs">{version.valid_from}</span>,
          },
          {
            key: "to",
            label: "Until",
            children: (
              <span className="numeric-cell text-xs">{version.valid_to ?? "— still in force"}</span>
            ),
          },
          {
            key: "reason",
            label: "Reason",
            span: columns,
            children: version.change_reason === "" ? "—" : version.change_reason,
          },
          {
            key: "changed_by",
            label: "Changed by",
            children: <span className="text-xs">{version.changed_by ?? "system"}</span>,
          },
          {
            key: "approved_by",
            label: "Approved by",
            children: (
              <span className="text-xs">
                {version.approved_by ?? "— not a change that needed approval"}
              </span>
            ),
          },
          ...Object.entries(parameters).map(([key, value]) => ({
            key,
            label: humanise(key),
            children: <span className="numeric-cell text-xs">{String(value)}</span>,
          })),
        ]}
      />

      {version.check_report !== null && (
        <details className="text-xs">
          <summary className="cursor-pointer text-slate">
            Checks run before this version went live
          </summary>
          <div className="mt-2">
            <CheckReportPanel report={version.check_report} />
          </div>
        </details>
      )}
      {version.check_report === null && (
        <Typography.Text type="secondary" className="text-xs">
          No check report: a rule being switched off has nothing to check, so the backtest from the
          request is kept instead of a fresh one.
        </Typography.Text>
      )}
    </div>
  );
}
