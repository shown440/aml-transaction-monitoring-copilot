/**
 * The rules screen: what the engine enforces, and how to change it.
 *
 * Three tabs, because three different people come here.
 *
 * **In force now** — the catalogue, generated from the rules the engine
 * is running. Every role may read it.
 * **Definitions** — the stored rules an administrator creates, retunes
 * and switches off.
 * **Approvals** — the queue for changes that reduce detection. Those wait
 * for a second person; tightening and creating do not.
 * **Tuning** — how each rule is performing against the analysts' own
 * verdicts, and the threshold proposals that follow. It sits here rather
 * than on a route of its own because acting on a proposal *is* rule
 * administration: the apply button posts to the same approval path the
 * tab beside it shows.
 *
 * The tab strip is controlled rather than uncontrolled so the catalogue
 * can hand an administrator straight to the Definitions tab. antd mounts
 * only the active tab, so landing on the catalogue costs nothing — but it
 * also means the authoring controls are invisible until someone changes
 * tab, which is why the catalogue carries that button.
 */

import { Badge, Tabs } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { useChangeRequests } from "@/features/rules/api/rules.queries";
import { ChangeRequestQueue } from "@/features/rules/components/ChangeRequestQueue";
import { RuleCatalogueTab } from "@/features/rules/components/RuleCatalogueTab";
import { RuleDefinitionsTab } from "@/features/rules/components/RuleDefinitionsTab";
import { RuleTuningTab } from "@/features/tuning/components/RuleTuningTab";

const DEFINITIONS_TAB = "definitions";

export function RulesPage(): ReactNode {
  const [activeTab, setActiveTab] = useState("catalogue");
  const pending = useChangeRequests({ status: "pending" });
  const pendingCount = pending.data?.total ?? 0;

  return (
    <Tabs
      activeKey={activeTab}
      onChange={setActiveTab}
      items={[
        {
          key: "catalogue",
          label: "In force now",
          children: (
            <RuleCatalogueTab
              onAdminister={() => {
                setActiveTab(DEFINITIONS_TAB);
              }}
            />
          ),
        },
        {
          key: DEFINITIONS_TAB,
          label: "Definitions",
          children: <RuleDefinitionsTab />,
        },
        {
          key: "tuning",
          label: "Tuning",
          children: <RuleTuningTab />,
        },
        {
          key: "approvals",
          label: (
            <Badge count={pendingCount} size="small" offset={[10, -2]}>
              <span>Approvals</span>
            </Badge>
          ),
          children: <ChangeRequestQueue />,
        },
      ]}
    />
  );
}
