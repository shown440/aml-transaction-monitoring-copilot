/**
 * Notification delivery: where compliance signals go, and what happened to them.
 *
 * Why this is its own screen rather than a settings panel: the
 * destination of a CRITICAL alert is a control, not a preference. An
 * examiner asking "who was told when this filing was approved, and was
 * it actually sent?" is asking about the two tables here, and an answer
 * buried in a preferences dialog reads as though nobody owns it.
 *
 * Both tabs open to a compliance officer; every write behind them needs
 * an administrator, and the API enforces that independently.
 */

import { Tabs, Typography } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { ChannelsTab } from "@/features/notifications/components/ChannelsTab";
import { OutboxTab } from "@/features/notifications/components/OutboxTab";

const { Title, Paragraph } = Typography;

export function NotificationsPage(): ReactNode {
  const [tab, setTab] = useState("channels");

  return (
    <div className="space-y-4">
      <div>
        <Title level={3} className="!mb-1">
          Notifications
        </Title>
        <Paragraph type="secondary" className="!mb-0">
          A notification says that something needs attention and where to look at it. It never
          carries the case: no customer, no account, no amount, no narrative. The detail stays
          behind authentication in this console.
        </Paragraph>
      </div>

      <Tabs
        activeKey={tab}
        onChange={setTab}
        destroyInactiveTabPane
        items={[
          { key: "channels", label: "Destinations", children: <ChannelsTab /> },
          { key: "outbox", label: "Outbox", children: <OutboxTab /> },
        ]}
      />
    </div>
  );
}
