/**
 * Upload a list version, then show what it would change.
 *
 * The modal has two states and the second one is the point. An upload
 * stores a *pending* version that screens nothing; what comes back is the
 * diff against the version in force. So the modal does not close on
 * success — it shows the counts, and warns when a file removes more names
 * than it adds, because a publisher's truncated download and a legitimate
 * batch of de-listings look identical in the file itself.
 *
 * Activation is not offered here. The person who uploaded cannot be the
 * person who activates, which the server refuses and a database
 * constraint refuses again, so offering the button to the uploader would
 * be offering a dead end.
 */

import { InboxOutlined } from "@ant-design/icons";
import { Alert, App, Descriptions, Form, Input, Modal, Statistic, Tag, Upload } from "antd";
import type { UploadFile } from "antd/es/upload/interface";
import { useState } from "react";
import type { ReactNode } from "react";

import { useUploadVersion } from "@/features/watchlists/api/watchlists.queries";
import { ACCEPTED_UPLOAD_TYPES } from "@/features/watchlists/constants/api-endpoints";
import { formatCount } from "@/shared/utils/format";
import { validatedValues } from "@/shared/utils/forms";
import type { WatchlistUploadResult } from "@/shared/types/domain";

interface UploadVersionModalProps {
  readonly code: string | undefined;
  readonly maxUploadBytes: number;
  readonly onClose: () => void;
}

interface UploadForm {
  readonly notes?: string;
}

export function UploadVersionModal({
  code,
  maxUploadBytes,
  onClose,
}: UploadVersionModalProps): ReactNode {
  const [form] = Form.useForm<UploadForm>();
  const { message } = App.useApp();
  const upload = useUploadVersion();
  const [file, setFile] = useState<UploadFile | null>(null);
  const [outcome, setOutcome] = useState<WatchlistUploadResult | null>(null);

  if (code === undefined) return null;

  const close = (): void => {
    form.resetFields();
    setFile(null);
    setOutcome(null);
    onClose();
  };

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    const raw = file?.originFileObj;
    if (!(raw instanceof File)) {
      message.error("Choose a file to upload.");
      return;
    }
    if (raw.size > maxUploadBytes) {
      message.error(
        `That file is larger than the ${formatCount(Math.floor(maxUploadBytes / 1_048_576))} MB limit.`,
      );
      return;
    }
    try {
      const result = await upload.mutateAsync({
        code,
        file: raw,
        notes: values.notes ?? "",
      });
      setOutcome(result);
      message.success("Parsed and stored as a pending version. It screens nothing until approved.");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The upload was refused.");
    }
  };

  return (
    <Modal
      open
      width={640}
      title={outcome === null ? `Upload a version of ${code}` : `${code} — pending version`}
      okText={outcome === null ? "Parse and store" : "Done"}
      okButtonProps={{ loading: upload.isPending }}
      cancelButtonProps={outcome === null ? {} : { style: { display: "none" } }}
      onOk={() => {
        if (outcome === null) void submit();
        else close();
      }}
      onCancel={close}
      destroyOnClose
    >
      {outcome === null ? (
        <Form form={form} layout="vertical">
          <Alert
            type="info"
            showIcon
            className="mb-4"
            message="Nothing screens as a result of this upload"
            description="The file is parsed, counted and compared against the version currently in force. A second person activates it afterwards, which is the point at which it starts screening."
          />

          <Form.Item label="List file" required>
            <Upload.Dragger
              accept={ACCEPTED_UPLOAD_TYPES}
              maxCount={1}
              multiple={false}
              // Parsed server-side. Uploading straight from the browser
              // would need a second code path for the same formats, and
              // two parsers disagree about aliases first.
              beforeUpload={() => false}
              fileList={file === null ? [] : [file]}
              onChange={(info) => {
                setFile(info.fileList[info.fileList.length - 1] ?? null);
              }}
            >
              <p className="ant-upload-drag-icon">
                <InboxOutlined />
              </p>
              <p className="ant-upload-text">CSV or XML export from the list publisher</p>
              <p className="ant-upload-hint">
                Reads OFAC and UN XML, and CSV with the column names publishers actually use.
              </p>
            </Upload.Dragger>
          </Form.Item>

          <Form.Item name="notes" label="Notes for the approver">
            <Input.TextArea
              rows={2}
              maxLength={500}
              placeholder="Weekly refresh downloaded 2026-12-19; row count reconciled against the publisher's figure"
            />
          </Form.Item>
        </Form>
      ) : (
        <UploadOutcome outcome={outcome} />
      )}
    </Modal>
  );
}

function UploadOutcome({ outcome }: { readonly outcome: WatchlistUploadResult }): ReactNode {
  const { version } = outcome;

  return (
    <div className="flex flex-col gap-4">
      {outcome.is_shrinking ? (
        <Alert
          type="warning"
          showIcon
          message="This file removes more names than it adds"
          description="That happens legitimately when a publisher de-lists in bulk, and it also happens when a download was truncated. Reconcile the row count against the publisher's own figure before anybody activates this version."
        />
      ) : null}

      <div className="flex gap-6">
        <Statistic title="Names" value={version.entry_count} />
        <Statistic title="Added" value={version.added_count} />
        <Statistic title="Removed" value={version.removed_count} />
        <Statistic title="Version" value={version.version} prefix="v" />
      </div>

      <Descriptions size="small" column={1} bordered>
        <Descriptions.Item label="Status">
          <Tag color="orange">{version.status}</Tag>
          <span className="text-muted">screens nothing until activated</span>
        </Descriptions.Item>
        <Descriptions.Item label="File">
          {version.source_filename} · {version.source_format.toUpperCase()}
        </Descriptions.Item>
        <Descriptions.Item label="Checksum">
          <span className="font-mono text-xs">{version.checksum}</span>
        </Descriptions.Item>
        {outcome.skipped_count > 0 ? (
          <Descriptions.Item label="Rows skipped">
            {formatCount(outcome.skipped_count)}
            <ul className="mt-2 list-disc pl-5 text-xs">
              {outcome.skipped.slice(0, 10).map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          </Descriptions.Item>
        ) : null}
        {outcome.duplicate_count > 0 ? (
          <Descriptions.Item label="Repeated publisher ids">
            {formatCount(outcome.duplicate_count)} — the first occurrence of each was kept
          </Descriptions.Item>
        ) : null}
        {outcome.added_sample.length > 0 ? (
          <Descriptions.Item label="Added (sample)">
            <span className="font-mono text-xs">{outcome.added_sample.join(", ")}</span>
          </Descriptions.Item>
        ) : null}
        {outcome.removed_sample.length > 0 ? (
          <Descriptions.Item label="Removed (sample)">
            <span className="font-mono text-xs">{outcome.removed_sample.join(", ")}</span>
          </Descriptions.Item>
        ) : null}
      </Descriptions>

      <Alert
        type="info"
        showIcon
        message="A compliance officer activates this, and it cannot be you"
        description="The maker-checker rule is enforced by the service and by a database constraint: the person who uploaded a version is refused when they try to activate it."
      />
    </div>
  );
}
