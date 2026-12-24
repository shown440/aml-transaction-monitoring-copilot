/**
 * The filing queue: everything drafted, awaiting a signature, or sent.
 *
 * The filters are deliberately plain. The one that matters is "awaiting
 * my approval", which is answered by the server and excludes the viewer's
 * own drafts — a maker-checker queue that includes your own work tells
 * you nothing about what you can actually sign.
 */

import { Alert, Button, Card, Form, Input, Select, Space, Switch } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { useFilings } from "@/features/filings/api/filings.queries";
import { DraftFilingModal } from "@/features/filings/components/DraftFilingModal";
import { FilingDetailDrawer } from "@/features/filings/components/FilingDetailDrawer";
import { FilingTable } from "@/features/filings/components/FilingTable";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import type { FilingStatus, FilingType } from "@/shared/types/domain";

export function FilingsTab(): ReactNode {
  const [status, setStatus] = useState<FilingStatus | undefined>(undefined);
  const [filingType, setFilingType] = useState<FilingType | undefined>(undefined);
  const [alertId, setAlertId] = useState("");
  const [awaitingMine, setAwaitingMine] = useState(false);
  const [page, setPage] = useState(1);
  const [drafting, setDrafting] = useState(false);
  const [openFilingId, setOpenFilingId] = useState<string | null>(null);

  const filings = useFilings({
    status,
    filingType,
    alertId,
    awaitingMyApproval: awaitingMine,
    page,
  });

  if (filings.isError) {
    return (
      <ErrorState
        error={filings.error}
        onRetry={() => {
          void filings.refetch();
        }}
      />
    );
  }

  const rows = filings.data?.filings ?? [];

  return (
    <Space direction="vertical" size="middle" className="w-full">
      <Alert
        type="info"
        showIcon
        message="This system does not transmit anything to a regulator."
        description={
          "It produces the document and records who drafted it, who approved it, and " +
          "when somebody reported having sent it. Transmission happens on the regulator's " +
          "own channel, and the acknowledgement reference is typed back in here."
        }
      />

      <Card size="small">
        <Form layout="inline" className="gap-y-2">
          <Form.Item label="Status">
            <Select<FilingStatus | undefined>
              allowClear
              placeholder="Any"
              style={{ width: 180 }}
              value={status}
              onChange={(value) => {
                setStatus(value);
                setPage(1);
              }}
              options={[
                { value: "draft", label: "Draft" },
                { value: "pending_approval", label: "Awaiting approval" },
                { value: "approved", label: "Approved" },
                { value: "submitted", label: "Submitted" },
                { value: "rejected", label: "Rejected" },
              ]}
            />
          </Form.Item>
          <Form.Item label="Type">
            <Select<FilingType | undefined>
              allowClear
              placeholder="Any"
              style={{ width: 120 }}
              value={filingType}
              onChange={(value) => {
                setFilingType(value);
                setPage(1);
              }}
              options={[
                { value: "ctr", label: "CTR" },
                { value: "str", label: "STR" },
              ]}
            />
          </Form.Item>
          <Form.Item label="Alert">
            <Input
              allowClear
              placeholder="ALT…"
              style={{ width: 200 }}
              value={alertId}
              onChange={(event) => {
                setAlertId(event.target.value.trim());
                setPage(1);
              }}
            />
          </Form.Item>
          <Form.Item label="Awaiting my approval">
            <Switch
              checked={awaitingMine}
              onChange={(checked) => {
                setAwaitingMine(checked);
                setPage(1);
              }}
            />
          </Form.Item>
          <Form.Item>
            <Button
              type="primary"
              onClick={() => {
                setDrafting(true);
              }}
            >
              Draft a filing
            </Button>
          </Form.Item>
        </Form>
      </Card>

      {filings.isPending ? (
        <TableSkeleton />
      ) : (
        <FilingTable
          filings={rows}
          total={filings.data.total}
          page={page}
          pageSize={features.tablePageSize}
          onPage={setPage}
          onOpen={setOpenFilingId}
        />
      )}

      <DraftFilingModal
        open={drafting}
        onClose={() => {
          setDrafting(false);
        }}
        onDrafted={setOpenFilingId}
      />
      <FilingDetailDrawer
        filingId={openFilingId}
        onClose={() => {
          setOpenFilingId(null);
        }}
      />
    </Space>
  );
}
