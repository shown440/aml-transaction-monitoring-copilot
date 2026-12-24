/**
 * One filing: what it says, who signed it, and the documents produced.
 *
 * Two things this drawer is careful about.
 *
 * **A produced document is immutable.** Pressing "Produce" a second time
 * returns the bytes stored the first time, and the panel says so, because
 * an analyst who edits nothing and presses again expecting a fresh render
 * would otherwise believe they had got one. The regulator holds the first
 * document; re-rendering it would make the copy on file and the copy in
 * their hands differ.
 *
 * **A download is checked, not trusted.** The response carries the
 * checksum recorded in the audit entry, the bytes are hashed in the
 * browser, and a mismatch refuses the save instead of writing a file that
 * does not match its own record.
 */

import { App, Alert, Button, Descriptions, Drawer, Space, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { downloadExport, useExportFiling, useFiling } from "@/features/filings/api/filings.queries";
import {
  FilingDecisionModal,
  type FilingDecision,
} from "@/features/filings/components/FilingDecisionModal";
import { RegulatorAcknowledgementPanel } from "@/features/filings/components/RegulatorAcknowledgementPanel";
import { EXPORT_FORMATS } from "@/features/filings/constants/api-endpoints";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, PanelSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type ExportFormat, type FilingExportRecord } from "@/shared/types/domain";
import { useSubmitForApproval } from "@/features/filings/api/filings.queries";
import { formatCount, formatDateTime, truncateHash } from "@/shared/utils/format";

interface FilingDetailDrawerProps {
  readonly filingId: string | null;
  readonly onClose: () => void;
}

export function FilingDetailDrawer({ filingId, onClose }: FilingDetailDrawerProps): ReactNode {
  const { message } = App.useApp();
  const detail = useFiling(filingId ?? undefined);
  const stage = useSubmitForApproval();
  const exportFiling = useExportFiling();
  const [decision, setDecision] = useState<FilingDecision | null>(null);
  const [busyFormat, setBusyFormat] = useState<ExportFormat | null>(null);

  const filing = detail.data?.filing ?? null;
  const exports = detail.data?.exports ?? [];
  const produced = new Map(exports.map((row) => [row.export_format, row]));

  const produce = async (format: ExportFormat): Promise<void> => {
    if (filing === null) return;
    const existed = produced.has(format);
    setBusyFormat(format);
    try {
      await exportFiling.mutateAsync({ filingId: filing.id, format });
      message.success(
        existed
          ? `The ${format.toUpperCase()} already produced for this filing was returned unchanged.`
          : `${format.toUpperCase()} produced.`,
      );
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The document could not be produced.");
    } finally {
      setBusyFormat(null);
    }
  };

  const download = async (format: ExportFormat): Promise<void> => {
    if (filing === null) return;
    setBusyFormat(format);
    try {
      const result = await downloadExport(filing.id, format);
      if (result.verified && result.checked) {
        message.success(`${result.filename} saved; its checksum matches the stored document.`);
      } else if (result.verified) {
        // Saved, but nothing was actually compared. Said plainly rather
        // than reported as a match: a deployment whose API does not expose
        // the checksum header to this origin has no download check at all.
        message.warning(
          `${result.filename} saved, but the response carried no checksum, so the bytes were not checked against the record.`,
        );
      } else {
        message.error(
          "The downloaded bytes do not match the checksum on the record. The file was not saved — report this.",
        );
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The download failed.");
    } finally {
      setBusyFormat(null);
    }
  };

  const columns: ColumnsType<FilingExportRecord> = [
    {
      title: "Format",
      dataIndex: "export_format",
      width: 90,
      render: (value: string) => <Tag>{value.toUpperCase()}</Tag>,
    },
    {
      title: "Size",
      dataIndex: "byte_size",
      width: 110,
      render: (value: number) => `${formatCount(value)} B`,
    },
    {
      title: "Checksum",
      dataIndex: "content_sha256",
      width: 150,
      render: (value: string) => <span className="font-mono text-xs">{truncateHash(value)}</span>,
    },
    {
      title: "Produced",
      dataIndex: "rendered_at",
      width: 180,
      render: (value: string) => <span className="text-muted">{formatDateTime(value)}</span>,
    },
    {
      title: "Substituted characters",
      dataIndex: "substitutions",
      render: (values: readonly string[]) =>
        values.length === 0 ? (
          <span className="text-muted">none</span>
        ) : (
          <Tag color="orange">{values.join(", ")}</Tag>
        ),
    },
  ];

  return (
    <Drawer
      open={filingId !== null}
      onClose={onClose}
      width={860}
      destroyOnClose
      title={filing?.filing_ref ?? "Filing"}
      extra={
        filing !== null ? (
          <Space>
            {filing.status === "draft" ? (
              <Button
                type="primary"
                loading={stage.isPending}
                onClick={() => {
                  void (async () => {
                    try {
                      await stage.mutateAsync({ filingId: filing.id });
                      message.success("Handed to a second person for approval.");
                    } catch (error) {
                      message.error(
                        error instanceof Error ? error.message : "It could not be handed over.",
                      );
                    }
                  })();
                }}
              >
                Ask for approval
              </Button>
            ) : null}

            {filing.status === "pending_approval" ? (
              <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
                <Button
                  danger
                  onClick={() => {
                    setDecision("reject");
                  }}
                >
                  Send back
                </Button>
                <Button
                  type="primary"
                  onClick={() => {
                    setDecision("approve");
                  }}
                >
                  Approve
                </Button>
              </RoleGuard>
            ) : null}

            {filing.is_submittable ? (
              <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
                <Button
                  type="primary"
                  onClick={() => {
                    setDecision("submitted");
                  }}
                >
                  Record as sent
                </Button>
              </RoleGuard>
            ) : null}
          </Space>
        ) : null
      }
    >
      {detail.isError ? (
        <ErrorState
          error={detail.error}
          onRetry={() => {
            void detail.refetch();
          }}
        />
      ) : detail.isPending || filing === null ? (
        <PanelSkeleton />
      ) : (
        <Space direction="vertical" size="middle" className="w-full">
          <Descriptions size="small" column={2} bordered>
            <Descriptions.Item label="Report">{filing.filing_type.toUpperCase()}</Descriptions.Item>
            <Descriptions.Item label="Status">{filing.status.replace("_", " ")}</Descriptions.Item>
            <Descriptions.Item label="Alert">
              <span className="font-mono">{filing.alert_id}</span>
            </Descriptions.Item>
            <Descriptions.Item label="Evidence hash">
              <span className="font-mono text-xs">{truncateHash(filing.evidence_hash, 12)}</span>
            </Descriptions.Item>
            <Descriptions.Item label="Drafted">
              {formatDateTime(filing.drafted_at)}
            </Descriptions.Item>
            <Descriptions.Item label="Approved">
              {filing.approved_at === null ? "—" : formatDateTime(filing.approved_at)}
            </Descriptions.Item>
            <Descriptions.Item label="Transmitted">
              {filing.submitted_at === null ? "—" : formatDateTime(filing.submitted_at)}
            </Descriptions.Item>
            <Descriptions.Item label="Acknowledgement">
              {filing.regulator_ack_ref === null || filing.regulator_ack_ref === ""
                ? "—"
                : filing.regulator_ack_ref}
            </Descriptions.Item>
          </Descriptions>

          {filing.rejection_reason !== null && filing.rejection_reason !== "" ? (
            <Alert
              type="error"
              showIcon
              message="Sent back"
              description={filing.rejection_reason}
            />
          ) : null}

          <div>
            <Typography.Title level={5}>Narrative as filed</Typography.Title>
            {/* A copy taken at drafting time, not a live read of the
                alert's narrative: re-screening the alert must not change
                what a submitted filing says. */}
            <Typography.Paragraph className="whitespace-pre-wrap">
              {filing.narrative_text}
            </Typography.Paragraph>
          </div>

          <div>
            <Typography.Title level={5}>Documents</Typography.Title>
            <Space className="mb-3" wrap>
              {EXPORT_FORMATS.map((format) => (
                <Space.Compact key={format}>
                  <Button
                    loading={busyFormat === format && exportFiling.isPending}
                    onClick={() => {
                      void produce(format);
                    }}
                  >
                    {produced.has(format)
                      ? `${format.toUpperCase()} produced`
                      : `Produce ${format.toUpperCase()}`}
                  </Button>
                  <Button
                    type="primary"
                    disabled={!produced.has(format)}
                    loading={busyFormat === format && !exportFiling.isPending}
                    onClick={() => {
                      void download(format);
                    }}
                  >
                    Download
                  </Button>
                </Space.Compact>
              ))}
            </Space>

            {exports.length === 0 ? (
              <Alert
                type="info"
                showIcon
                message="No document has been produced from this filing yet."
                description="Producing one stores it exactly as rendered. Every later request returns those same bytes."
              />
            ) : (
              <Table<FilingExportRecord>
                rowKey="id"
                size="small"
                columns={columns}
                dataSource={[...exports]}
                pagination={false}
              />
            )}
          </div>

          {/* Last, because it is the only part of the drawer about
              something that happened outside this system. */}
          <RegulatorAcknowledgementPanel filing={filing} />
        </Space>
      )}

      <FilingDecisionModal
        filing={filing}
        decision={decision}
        onClose={() => {
          setDecision(null);
        }}
      />
    </Drawer>
  );
}
