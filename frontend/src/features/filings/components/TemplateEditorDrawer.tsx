/**
 * The export template editor: what goes in the document, and where.
 *
 * It edits a *copy*. Saving authors a new pending version; it never
 * changes the version in force, and a second person has to put the result
 * into force. So an administrator can experiment here as long as they
 * like and nothing a regulator receives changes until somebody signs.
 *
 * The validator's problems are listed in full rather than one at a time.
 * The server returns all of them for that reason, and an author fixing a
 * template one error per round trip stops reading the errors.
 *
 * Only `header` and `rows` exist, because all three formats need exactly
 * those two: a header element plus a repeating transaction element, a CSV
 * whose header columns repeat on each row, a PDF label block above a
 * table. A third section would be one more thing to get wrong.
 */

import {
  App,
  Alert,
  Button,
  Col,
  Drawer,
  Form,
  Input,
  Row,
  Select,
  Space,
  Switch,
  Tabs,
  Typography,
} from "antd";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import {
  useAuthorVersion,
  usePreviewTemplate,
  type PreviewResult,
} from "@/features/filings/api/filings.queries";
import { TemplateFieldsEditor } from "@/features/filings/components/TemplateFieldsEditor";
import { TemplatePreviewPanel } from "@/features/filings/components/TemplatePreviewPanel";
import {
  CSV_DELIMITERS,
  LITERAL_SOURCE,
  PDF_PAGE_SIZES,
} from "@/features/filings/constants/api-endpoints";
import { ApiError } from "@/shared/api/client";
import type {
  FilingFieldCatalogue,
  FilingTemplate,
  TemplateBody,
  TemplateField,
  TemplateOptions,
} from "@/shared/types/domain";

interface TemplateEditorDrawerProps {
  readonly template: FilingTemplate | null;
  /** The version in force, which the editor opens as its starting point. */
  readonly body: TemplateBody | null;
  readonly catalogue: FilingFieldCatalogue | undefined;
  readonly canAuthor: boolean;
  readonly onClose: () => void;
}

/** Problems the server found, pulled out of the 422 envelope. */
function problemsOf(error: unknown): readonly string[] {
  if (!(error instanceof ApiError)) return [];
  const problems = error.details.problems;
  if (!Array.isArray(problems)) return [];
  return problems.filter((entry): entry is string => typeof entry === "string");
}

export function TemplateEditorDrawer({
  template,
  body,
  catalogue,
  canAuthor,
  onClose,
}: TemplateEditorDrawerProps): ReactNode {
  const { message } = App.useApp();
  const author = useAuthorVersion();
  const preview = usePreviewTemplate();

  const [header, setHeader] = useState<readonly TemplateField[]>([]);
  const [rows, setRows] = useState<readonly TemplateField[]>([]);
  const [options, setOptions] = useState<TemplateOptions | null>(null);
  const [notes, setNotes] = useState("");
  const [filingId, setFilingId] = useState("");
  const [rendered, setRendered] = useState<PreviewResult | null>(null);
  const [problems, setProblems] = useState<readonly string[]>([]);

  // Reload the draft whenever a different template is opened. Keeping the
  // previous one would silently offer a CTR mapping as a starting point
  // for an STR.
  useEffect(() => {
    setHeader(body?.header ?? []);
    setRows(body?.rows ?? []);
    setOptions(body?.options ?? null);
    setNotes("");
    setRendered(null);
    setProblems([]);
  }, [body, template?.id]);

  // An object URL outlives the component unless it is released, and a PDF
  // preview is a few hundred kilobytes a time.
  useEffect(
    () => () => {
      if (rendered?.objectUrl !== undefined && rendered.objectUrl !== "") {
        URL.revokeObjectURL(rendered.objectUrl);
      }
    },
    [rendered],
  );

  if (template === null || options === null) return null;

  const draft: TemplateBody = { header, rows, options };
  const literalSource = catalogue?.literal_source ?? LITERAL_SOURCE;

  const setOption = <K extends keyof TemplateOptions>(key: K, value: TemplateOptions[K]): void => {
    setOptions({ ...options, [key]: value });
  };

  const runPreview = async (): Promise<void> => {
    setProblems([]);
    try {
      const result = await preview.mutateAsync({
        body: draft,
        format: template.export_format,
        filingId: filingId.trim() === "" ? undefined : filingId.trim(),
      });
      setRendered(result);
    } catch (error) {
      const found = problemsOf(error);
      setProblems(found);
      if (found.length === 0) {
        message.error(error instanceof Error ? error.message : "The preview failed.");
      }
    }
  };

  const save = async (): Promise<void> => {
    setProblems([]);
    try {
      const result = await author.mutateAsync({ code: template.code, body: draft, notes });
      message.success(
        `Version ${String(result.version.version)} stored as pending. It renders nothing until a second person puts it in force.`,
      );
      onClose();
    } catch (error) {
      const found = problemsOf(error);
      setProblems(found);
      if (found.length === 0) {
        message.error(error instanceof Error ? error.message : "The version was refused.");
      }
    }
  };

  return (
    <Drawer
      open
      onClose={onClose}
      width="90%"
      destroyOnClose
      title={`${template.code} — ${template.name}`}
      extra={
        <Space>
          <Input
            placeholder="Preview against a filing id (optional)"
            style={{ width: 300 }}
            value={filingId}
            onChange={(event) => {
              setFilingId(event.target.value);
            }}
          />
          <Button
            loading={preview.isPending}
            onClick={() => {
              void runPreview();
            }}
          >
            Preview
          </Button>
          {canAuthor ? (
            <Button
              type="primary"
              loading={author.isPending}
              onClick={() => {
                void save();
              }}
            >
              Save as pending version
            </Button>
          ) : null}
        </Space>
      }
    >
      <Space direction="vertical" size="middle" className="w-full">
        {!canAuthor ? (
          <Alert
            type="info"
            showIcon
            message="You can read this mapping and preview it, but not change it."
            description="Authoring a template version is an administrator's act, and putting one in force is a compliance officer's."
          />
        ) : null}

        {problems.length > 0 ? (
          <Alert
            type="error"
            showIcon
            message={`The template was refused — ${String(problems.length)} problem${problems.length === 1 ? "" : "s"}.`}
            description={
              <ul className="mb-0 list-disc pl-5">
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            }
          />
        ) : null}

        <Row gutter={16}>
          <Col span={14}>
            <Tabs
              size="small"
              items={[
                {
                  key: "header",
                  label: `Header (${String(header.length)})`,
                  children: (
                    <Space direction="vertical" size="small" className="w-full">
                      <Typography.Text type="secondary">
                        Resolved once per filing: the reporting entity, the reference, the customer,
                        the narrative.
                      </Typography.Text>
                      <TemplateFieldsEditor
                        fields={header}
                        catalogue={catalogue?.report_fields ?? []}
                        literalSource={literalSource}
                        disabled={!canAuthor}
                        onChange={setHeader}
                      />
                    </Space>
                  ),
                },
                {
                  key: "rows",
                  label: `Rows (${String(rows.length)})`,
                  children: (
                    <Space direction="vertical" size="small" className="w-full">
                      <Typography.Text type="secondary">
                        Resolved once per transaction in the alert&rsquo;s scope.
                      </Typography.Text>
                      <TemplateFieldsEditor
                        fields={rows}
                        catalogue={catalogue?.transaction_fields ?? []}
                        literalSource={literalSource}
                        disabled={!canAuthor}
                        onChange={setRows}
                      />
                    </Space>
                  ),
                },
                {
                  key: "options",
                  label: `${template.export_format.toUpperCase()} settings`,
                  children: (
                    <Form layout="vertical" size="small">
                      {template.export_format === "xml" ? (
                        <>
                          <Form.Item label="Root element">
                            <Input
                              value={options.xml_root}
                              disabled={!canAuthor}
                              onChange={(event) => {
                                setOption("xml_root", event.target.value);
                              }}
                            />
                          </Form.Item>
                          <Form.Item label="Header element">
                            <Input
                              value={options.xml_header_element}
                              disabled={!canAuthor}
                              onChange={(event) => {
                                setOption("xml_header_element", event.target.value);
                              }}
                            />
                          </Form.Item>
                          <Form.Item label="Transaction element">
                            <Input
                              value={options.xml_record_element}
                              disabled={!canAuthor}
                              onChange={(event) => {
                                setOption("xml_record_element", event.target.value);
                              }}
                            />
                          </Form.Item>
                          <Form.Item
                            label="Default namespace"
                            extra="Empty means no namespace, which is what goAML's own samples use."
                          >
                            <Input
                              value={options.xml_namespace}
                              disabled={!canAuthor}
                              onChange={(event) => {
                                setOption("xml_namespace", event.target.value);
                              }}
                            />
                          </Form.Item>
                        </>
                      ) : null}

                      {template.export_format === "csv" ? (
                        <>
                          <Form.Item label="Delimiter">
                            <Select
                              value={options.csv_delimiter}
                              disabled={!canAuthor}
                              options={CSV_DELIMITERS.map((value) => ({
                                value,
                                label: value === "\t" ? "tab" : value,
                              }))}
                              onChange={(value: string) => {
                                setOption("csv_delimiter", value);
                              }}
                            />
                          </Form.Item>
                          <Form.Item label="Write the header row">
                            <Switch
                              checked={options.csv_include_header}
                              disabled={!canAuthor}
                              onChange={(checked) => {
                                setOption("csv_include_header", checked);
                              }}
                            />
                          </Form.Item>
                        </>
                      ) : null}

                      {template.export_format === "pdf" ? (
                        <>
                          <Form.Item label="Page size">
                            <Select
                              value={options.pdf_page_size}
                              disabled={!canAuthor}
                              options={PDF_PAGE_SIZES.map((value) => ({
                                value,
                                label: value.toUpperCase(),
                              }))}
                              onChange={(value: string) => {
                                setOption("pdf_page_size", value);
                              }}
                            />
                          </Form.Item>
                          <Form.Item label="Title">
                            <Input
                              value={options.pdf_title}
                              disabled={!canAuthor}
                              onChange={(event) => {
                                setOption("pdf_title", event.target.value);
                              }}
                            />
                          </Form.Item>
                          <Form.Item
                            label="Footer on every page"
                            extra="A classification marking, or the institution's own handling instruction."
                          >
                            <Input
                              value={options.pdf_footer}
                              disabled={!canAuthor}
                              onChange={(event) => {
                                setOption("pdf_footer", event.target.value);
                              }}
                            />
                          </Form.Item>
                        </>
                      ) : null}

                      <Form.Item
                        label="Notes for the approver"
                        extra="What changed and why. Stored on the version, which is what the second person reads."
                      >
                        <Input.TextArea
                          rows={3}
                          value={notes}
                          disabled={!canAuthor}
                          onChange={(event) => {
                            setNotes(event.target.value);
                          }}
                        />
                      </Form.Item>
                    </Form>
                  ),
                },
              ]}
            />
          </Col>
          <Col span={10}>
            <TemplatePreviewPanel preview={rendered} />
          </Col>
        </Row>
      </Space>
    </Drawer>
  );
}
