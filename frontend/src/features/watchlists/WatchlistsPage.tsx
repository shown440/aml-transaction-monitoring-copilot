/**
 * Sanctions and watchlist screening.
 *
 * Three tabs, because three different people come here. An administrator
 * registers a source and uploads a file. A compliance officer decides
 * whether that file goes into force and whether a discounted match is
 * accepted. An analyst tests a name against what is live while working a
 * case.
 *
 * The tab strip is controlled for the same reason the rules screen's is:
 * antd mounts only the active tab, so a control one tab away is invisible
 * rather than merely unclicked, and the lists tab needs to be able to
 * hand somebody to the name test.
 */

import { Badge, Tabs } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { useExemptions } from "@/features/watchlists/api/watchlists.queries";
import { ExemptionsTab } from "@/features/watchlists/components/ExemptionsTab";
import { NameTestTab } from "@/features/watchlists/components/NameTestTab";
import { WatchlistsTab } from "@/features/watchlists/components/WatchlistsTab";

export function WatchlistsPage(): ReactNode {
  const [activeTab, setActiveTab] = useState("lists");
  const exemptions = useExemptions();
  // Awaiting a second signature. Counted here rather than inside the tab
  // so the badge is visible without opening it — an exemption nobody
  // notices is a match that keeps alerting.
  const awaiting = (exemptions.data?.exemptions ?? []).filter((row) => !row.is_active).length;

  return (
    <Tabs
      activeKey={activeTab}
      onChange={setActiveTab}
      items={[
        { key: "lists", label: "Lists", children: <WatchlistsTab /> },
        { key: "name-test", label: "Test a name", children: <NameTestTab /> },
        {
          key: "exemptions",
          label: (
            <Badge count={awaiting} size="small" offset={[10, -2]}>
              <span>Exemptions</span>
            </Badge>
          ),
          children: <ExemptionsTab />,
        },
      ]}
    />
  );
}
