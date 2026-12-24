/**
 * Regulatory filings and the templates that render them.
 *
 * Two tabs, because two different jobs happen here. An analyst drafts a
 * CTR or an STR on an alert and produces the document. An administrator
 * decides what that document *contains* — which system field lands in
 * which element — and a compliance officer puts that mapping into force.
 *
 * The badge counts filings awaiting a second signature, and it is counted
 * here rather than inside the tab so it is visible without opening it: a
 * filing nobody notices is a reporting deadline nobody is working to.
 *
 * The tab strip is controlled, like the rules and watchlist screens, for
 * the same reason — antd mounts only the active tab, so the two tabs can
 * hand work to each other.
 */

import { Badge, Tabs } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { useFilings, useOutstandingFilings } from "@/features/filings/api/filings.queries";
import { FilingsTab } from "@/features/filings/components/FilingsTab";
import { OutstandingFilingsTab } from "@/features/filings/components/OutstandingFilingsTab";
import { TemplatesTab } from "@/features/filings/components/TemplatesTab";

export function FilingsPage(): ReactNode {
  const [activeTab, setActiveTab] = useState("filings");
  // Server-side filter, not a client-side count: `awaiting_my_approval`
  // excludes this user's own drafts, which is the whole point — a
  // maker-checker queue that shows you your own work is a to-do list.
  const awaiting = useFilings({ awaitingMyApproval: true, pageSize: 1 });
  // The badge counts only the overdue ones, not everything outstanding:
  // waiting is the normal state of a transmitted filing, and a badge that
  // sits at nine forever is a badge nobody reads.
  const overdue = useOutstandingFilings(true);

  return (
    <Tabs
      activeKey={activeTab}
      onChange={setActiveTab}
      items={[
        {
          key: "filings",
          label: (
            <Badge count={awaiting.data?.total ?? 0} size="small" offset={[10, -2]}>
              <span>Filings</span>
            </Badge>
          ),
          children: <FilingsTab />,
        },
        {
          key: "outstanding",
          label: (
            <Badge count={overdue.data?.overdue ?? 0} size="small" offset={[10, -2]}>
              <span>Awaiting response</span>
            </Badge>
          ),
          children: <OutstandingFilingsTab />,
        },
        { key: "templates", label: "Export templates", children: <TemplatesTab /> },
      ]}
    />
  );
}
