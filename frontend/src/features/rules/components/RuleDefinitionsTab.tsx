/**
 * Administration of the stored rule definitions.
 *
 * The stored rules an administrator creates, retunes and switches off.
 * Rules are data with versions, so following a circular is a change made
 * here rather than a deploy.
 *
 * Behind the `thresholdAdmin` flag, which exists so a deployment that has
 * not trained its administrators yet can ship the rest of the system
 * without this screen. Hiding it is a deployment choice, not a control —
 * the endpoints enforce the role regardless.
 */

import { Alert, Button } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { useRuleDefinitions, useRuleTemplates } from "@/features/rules/api/rules.queries";
import { RuleDefinitionsTable } from "@/features/rules/components/RuleDefinitionsTable";
import { RuleFormModal } from "@/features/rules/components/RuleFormModal";
import { RuleVersionsDrawer } from "@/features/rules/components/RuleVersionsDrawer";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import { rolesAtLeast, type RuleDefinition } from "@/shared/types/domain";

export function RuleDefinitionsTab(): ReactNode {
  const definitions = useRuleDefinitions("all");
  const templates = useRuleTemplates();
  const [editing, setEditing] = useState<RuleDefinition | null>(null);
  const [creating, setCreating] = useState(false);
  const [historyFor, setHistoryFor] = useState<string | undefined>(undefined);

  if (!features.thresholdAdmin) {
    return (
      <Alert
        type="info"
        showIcon
        message="Rule administration is switched off in this deployment"
        description="Set VITE_ENABLE_THRESHOLD_ADMIN=true to show it. The endpoints behind it still enforce the administrator role, so this flag changes what is offered, never what is allowed."
      />
    );
  }

  if (definitions.isPending || templates.isPending) return <TableSkeleton rows={7} />;
  if (definitions.isError) {
    return (
      <ErrorState
        error={definitions.error}
        onRetry={() => {
          void definitions.refetch();
        }}
      />
    );
  }
  if (templates.isError) {
    return (
      <ErrorState
        error={templates.error}
        onRetry={() => {
          void templates.refetch();
        }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Alert
        type="info"
        showIcon
        message="Rules are data; the logic that decides is code"
        description="An administrator creates a rule by giving one of the reviewed templates its own parameters. The seven templates keep their hand-written test suites, so the body that runs in production is the body those tests exercise — and a new rule inherits the generated conformance, boundary and backtest checks instead of a test file nobody wrote."
      />

      <div className="flex justify-end">
        <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
          <Button
            type="primary"
            onClick={() => {
              setCreating(true);
            }}
          >
            Create a rule
          </Button>
        </RoleGuard>
      </div>

      <RuleDefinitionsTable
        definitions={definitions.data.definitions}
        onEdit={(definition) => {
          setEditing(definition);
        }}
        onHistory={(ruleId) => {
          setHistoryFor(ruleId);
        }}
      />

      <RuleFormModal
        open={creating || editing !== null}
        templates={templates.data.templates}
        definition={editing ?? undefined}
        onClose={() => {
          setCreating(false);
          setEditing(null);
        }}
      />

      <RuleVersionsDrawer
        ruleId={historyFor}
        onClose={() => {
          setHistoryFor(undefined);
        }}
      />
    </div>
  );
}
