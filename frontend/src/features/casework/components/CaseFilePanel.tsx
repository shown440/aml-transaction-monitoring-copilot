/**
 * The case file: the human record that sits under the machine's verdict.
 *
 * Three things about this panel encode decisions rather than taste.
 *
 * **Nothing can be edited.** There is no edit button on a note and no
 * replace button on a document, because the API has neither. A mistake is
 * retracted or withdrawn, both of which keep the row and add a person and
 * a reason. A retracted note is struck through and still readable — "we
 * wrote this and then withdrew it" is itself a fact about the case.
 *
 * **Withdrawing a document says what it destroys.** The confirmation
 * names the consequence in words: the bytes are deleted and the record of
 * the document stays. That is the only erasure path in the application,
 * and a dialog that said "are you sure?" would be hiding the only part
 * worth reading.
 *
 * **A download states whether the checksum was checked.** Not whether it
 * passed — whether it was checked. The digest header is only readable if
 * the API exposes it to this origin, and treating an absent header as a
 * pass would make the check succeed on every download while verifying
 * nothing.
 */

import { DeleteOutlined, DownloadOutlined, UploadOutlined } from "@ant-design/icons";
import { App, Button, Card, Form, Input, Modal, Select, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useAuth } from "@/features/auth/AuthProvider";
import {
  useAddAttachment,
  useAddNote,
  useCaseFile,
  useCaseVocabulary,
  useDownloadAttachment,
  useRetractNote,
  useWithdrawAttachment,
} from "@/features/casework/api/casework.queries";
import {
  NOTE_MAX_LENGTH,
  NOTE_MIN_LENGTH,
  REASON_MAX_LENGTH,
  REASON_MIN_LENGTH,
} from "@/features/casework/constants/api-endpoints";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import type { CaseAttachment, CaseNote, NoteKind } from "@/shared/types/domain";
import { formatBytes, formatDateTime, truncateHash } from "@/shared/utils/format";
import { saveBlob, sha256Hex } from "@/shared/utils/download";

interface NoteForm {
  readonly kind: NoteKind;
  readonly body: string;
}

interface UploadForm {
  readonly kind: string;
  readonly description: string;
}

interface ReasonForm {
  readonly reason: string;
}

/** What the reason dialog is about, or `null` when it is closed. */
type Reversal =
  | { readonly target: "note"; readonly id: string }
  | { readonly target: "attachment"; readonly id: string; readonly filename: string };

interface CaseFilePanelProps {
  readonly alertId: string;
}

export function CaseFilePanel({ alertId }: CaseFilePanelProps): ReactNode {
  const { message, modal } = App.useApp();
  const { can } = useAuth();

  const vocabulary = useCaseVocabulary();
  const caseFile = useCaseFile(alertId);

  const addNote = useAddNote(alertId);
  const retractNote = useRetractNote(alertId);
  const addAttachment = useAddAttachment(alertId);
  const withdrawAttachment = useWithdrawAttachment(alertId);
  const download = useDownloadAttachment();

  const [noteForm] = Form.useForm<NoteForm>();
  const [uploadForm] = Form.useForm<UploadForm>();
  const [reasonForm] = Form.useForm<ReasonForm>();

  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [reversal, setReversal] = useState<Reversal | null>(null);

  if (caseFile.isPending || vocabulary.isPending) return <TableSkeleton rows={3} />;
  if (caseFile.isError) {
    return <ErrorState error={caseFile.error} onRetry={() => void caseFile.refetch()} />;
  }
  if (vocabulary.isError) {
    return <ErrorState error={vocabulary.error} onRetry={() => void vocabulary.refetch()} />;
  }

  const { notes, attachments, attachments_held, attachments_limit, stored_bytes } = caseFile.data;
  const accept = vocabulary.data.accepted_extensions.join(",");
  const atLimit = attachments_held >= attachments_limit;

  async function handleAddNote(values: NoteForm): Promise<void> {
    await addNote.mutateAsync(values);
    noteForm.resetFields();
    message.success("Note added to the case file.");
  }

  async function handleUpload(values: UploadForm): Promise<void> {
    if (selectedFile === null) {
      message.error("Choose a file first.");
      return;
    }
    await addAttachment.mutateAsync({
      file: selectedFile,
      kind: values.kind,
      description: values.description,
    });
    setIsUploadOpen(false);
    setSelectedFile(null);
    uploadForm.resetFields();
    message.success("Document attached.");
  }

  async function handleDownload(attachment: CaseAttachment): Promise<void> {
    const document_ = await download.mutateAsync(attachment.id);
    const declared = document_.headers.get("X-Content-SHA256");
    if (declared === null) {
      // Saved, but the screen must not claim the bytes were verified:
      // nothing was compared.
      saveBlob(document_.blob, attachment.filename);
      message.warning("Saved. The response carried no checksum, so the bytes were not checked.");
      return;
    }
    if ((await sha256Hex(document_.blob)) !== declared.toLowerCase()) {
      message.error("The downloaded bytes do not match their checksum. The file was not saved.");
      return;
    }
    saveBlob(document_.blob, attachment.filename);
    message.success("Saved, and the checksum matched.");
  }

  async function handleReversal(values: ReasonForm): Promise<void> {
    if (reversal === null) return;
    if (reversal.target === "note") {
      await retractNote.mutateAsync({ noteId: reversal.id, reason: values.reason });
      message.success("Note retracted. Its text stays in the record.");
    } else {
      await withdrawAttachment.mutateAsync({ attachmentId: reversal.id, reason: values.reason });
      message.success("Document withdrawn. The bytes are gone; the record of it stays.");
    }
    setReversal(null);
    reasonForm.resetFields();
  }

  const columns: ColumnsType<CaseAttachment> = [
    {
      title: "Document",
      dataIndex: "filename",
      render: (filename: string, attachment) => (
        <Space direction="vertical" size={0}>
          <span
            className={attachment.withdrawn_at === null ? "font-mono" : "font-mono line-through"}
          >
            {filename}
          </span>
          {attachment.description === "" ? null : (
            <span className="text-xs text-subtle">{attachment.description}</span>
          )}
        </Space>
      ),
    },
    { title: "Kind", dataIndex: "kind_label", width: 150 },
    {
      title: "Size",
      dataIndex: "byte_size",
      width: 100,
      render: (size: number) => formatBytes(size),
    },
    {
      title: "Checksum",
      dataIndex: "content_sha256",
      width: 130,
      render: (digest: string) => (
        <Tooltip title={digest}>
          <span className="font-mono text-xs">{truncateHash(digest)}</span>
        </Tooltip>
      ),
    },
    {
      title: "Added",
      dataIndex: "created_at",
      width: 170,
      render: (created: string) => formatDateTime(created),
    },
    {
      title: "",
      key: "actions",
      width: 200,
      render: (_, attachment) =>
        attachment.withdrawn_at === null ? (
          <Space size="small">
            <Button
              size="small"
              icon={<DownloadOutlined />}
              loading={download.isPending}
              onClick={() => {
                void handleDownload(attachment);
              }}
            >
              Download
            </Button>
            {can("compliance_officer") ? (
              <Button
                size="small"
                danger
                icon={<DeleteOutlined />}
                onClick={() => {
                  modal.confirm({
                    title: "Withdraw this document?",
                    content:
                      "The stored bytes are destroyed and cannot be recovered. The record of the document — who uploaded it, its name, size and checksum — stays, together with your reason.",
                    okText: "Continue",
                    okButtonProps: { danger: true },
                    onOk: () => {
                      setReversal({
                        target: "attachment",
                        id: attachment.id,
                        filename: attachment.filename,
                      });
                    },
                  });
                }}
              >
                Withdraw
              </Button>
            ) : null}
          </Space>
        ) : (
          <Tooltip title={attachment.withdrawal_reason ?? ""}>
            <Tag color="default">Withdrawn {formatDateTime(attachment.withdrawn_at)}</Tag>
          </Tooltip>
        ),
    },
  ];

  return (
    <>
      <Card
        title="Case file"
        extra={
          <Space size="small">
            <span className="text-xs text-subtle">
              {attachments_held} of {attachments_limit} documents · {formatBytes(stored_bytes)}
            </span>
            <Button
              size="small"
              icon={<UploadOutlined />}
              disabled={atLimit}
              onClick={() => {
                setIsUploadOpen(true);
              }}
            >
              Attach document
            </Button>
          </Space>
        }
      >
        <Space direction="vertical" size="middle" className="w-full">
          {/* ── The timeline ── */}
          {notes.length === 0 ? (
            <span className="text-sm text-subtle">
              No notes yet. The rule evidence says what fired; a note says what was done about it.
            </span>
          ) : (
            notes.map((note: CaseNote) => (
              <div key={note.id} className="border-l-2 border-hairline pl-3">
                <Space size="small" wrap>
                  <Tag style={{ margin: 0 }}>{note.kind_label}</Tag>
                  <span className="text-xs text-subtle">{formatDateTime(note.created_at)}</span>
                  {note.retracted_at === null ? null : (
                    <Tooltip title={note.retraction_reason ?? ""}>
                      <Tag color="default" style={{ margin: 0 }}>
                        Retracted {formatDateTime(note.retracted_at)}
                      </Tag>
                    </Tooltip>
                  )}
                </Space>
                <p
                  className={
                    note.retracted_at === null
                      ? "mb-0 mt-1 whitespace-pre-wrap text-sm"
                      : "mb-0 mt-1 whitespace-pre-wrap text-sm text-subtle line-through"
                  }
                >
                  {note.body}
                </p>
                {note.retracted_at === null && can("supervisor") ? (
                  <Button
                    type="link"
                    size="small"
                    className="px-0"
                    onClick={() => {
                      setReversal({ target: "note", id: note.id });
                    }}
                  >
                    Retract
                  </Button>
                ) : null}
              </div>
            ))
          )}

          {/* ── Documents ── */}
          {attachments.length === 0 ? null : (
            <Table<CaseAttachment>
              rowKey="id"
              size="small"
              pagination={false}
              columns={columns}
              dataSource={[...attachments]}
            />
          )}

          {/* ── Add a note ── */}
          <Form<NoteForm>
            form={noteForm}
            layout="vertical"
            requiredMark={false}
            initialValues={{ kind: "observation" }}
            onFinish={(values) => {
              void handleAddNote(values);
            }}
          >
            <Form.Item name="kind" label="Note kind" rules={[{ required: true }]}>
              <Select options={[...vocabulary.data.note_kinds]} style={{ maxWidth: 280 }} />
            </Form.Item>
            <Form.Item
              name="body"
              label="Note"
              rules={[
                { required: true, message: "A note is required." },
                {
                  min: NOTE_MIN_LENGTH,
                  message: `At least ${String(NOTE_MIN_LENGTH)} characters — "spoke to customer" is not a case note.`,
                },
                { max: NOTE_MAX_LENGTH, message: "Long material belongs in an attachment." },
              ]}
            >
              <Input.TextArea
                rows={3}
                showCount
                maxLength={NOTE_MAX_LENGTH}
                placeholder="What was done, what was found, who was spoken to."
              />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={addNote.isPending}>
              Add note
            </Button>
          </Form>
        </Space>
      </Card>

      {/* ── Upload ── */}
      <Modal
        open={isUploadOpen}
        title="Attach a document"
        okText="Attach"
        confirmLoading={addAttachment.isPending}
        destroyOnClose
        onOk={() => {
          uploadForm.submit();
        }}
        onCancel={() => {
          setIsUploadOpen(false);
          setSelectedFile(null);
        }}
      >
        <Form<UploadForm>
          form={uploadForm}
          layout="vertical"
          requiredMark={false}
          initialValues={{ kind: "statement", description: "" }}
          onFinish={(values) => {
            void handleUpload(values);
          }}
        >
          <Form.Item label="File">
            {/* A plain input rather than antd's Upload: that component
                wants to own the request, and this one must go through the
                shared client so it gets the token, the refresh-and-replay
                on a 401 and the typed error envelope. */}
            <input
              type="file"
              aria-label="File"
              accept={accept}
              onChange={(event) => {
                setSelectedFile(event.target.files?.[0] ?? null);
              }}
            />
            <div className="mt-1 text-xs text-subtle">
              Accepted: {vocabulary.data.accepted_extensions.join(", ")}. The file is checked
              against its declared type before it is stored.
            </div>
          </Form.Item>
          <Form.Item name="kind" label="Document kind" rules={[{ required: true }]}>
            <Select options={[...vocabulary.data.attachment_kinds]} />
          </Form.Item>
          <Form.Item name="description" label="What it shows (optional)">
            <Input maxLength={500} placeholder="Branch counter deposit slips, 4–11 March" />
          </Form.Item>
        </Form>
      </Modal>

      {/* ── The one reason dialog, for both reversals ── */}
      <Modal
        open={reversal !== null}
        title={reversal?.target === "note" ? "Retract this note" : "Withdraw this document"}
        okText="Record"
        confirmLoading={retractNote.isPending || withdrawAttachment.isPending}
        destroyOnClose
        onOk={() => {
          reasonForm.submit();
        }}
        onCancel={() => {
          setReversal(null);
        }}
      >
        <Form<ReasonForm>
          form={reasonForm}
          layout="vertical"
          requiredMark={false}
          onFinish={(values) => {
            void handleReversal(values);
          }}
        >
          <Form.Item
            name="reason"
            label="Reason"
            rules={[
              { required: true, message: "A reason is required." },
              {
                min: REASON_MIN_LENGTH,
                message: `At least ${String(REASON_MIN_LENGTH)} characters.`,
              },
              { max: REASON_MAX_LENGTH, message: "Keep it to a sentence." },
            ]}
          >
            <Input.TextArea
              rows={2}
              placeholder="Why this is being reversed. It is recorded against your name."
            />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
