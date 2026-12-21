/**
 * The rendered document, before anybody signs for the template.
 *
 * Two warnings this panel must carry.
 *
 * A preview built from the **sample** proves only that the template
 * renders; the sample is fictional and complete, and a real filing with a
 * missing national id is the case that fails. So the panel says which was
 * used, and the editor offers a real filing reference.
 *
 * **Substituted characters** are reported per field. The core PDF fonts
 * are Latin-1 only, so a Bengali name in a PDF is dropped glyph by glyph
 * rather than refused — the renderer replaces what it cannot represent
 * and reports every field it did that to, and a reader of the document
 * needs to know which fields to read elsewhere.
 */

import { Alert, Empty, Space, Typography } from "antd";
import type { ReactNode } from "react";

import type { PreviewResult } from "@/features/filings/api/filings.queries";

interface TemplatePreviewPanelProps {
  readonly preview: PreviewResult | null;
}

export function TemplatePreviewPanel({ preview }: TemplatePreviewPanelProps): ReactNode {
  if (preview === null) {
    return (
      <Empty
        description="Preview the template to see what it produces."
        image={Empty.PRESENTED_IMAGE_SIMPLE}
      />
    );
  }

  return (
    <Space direction="vertical" size="small" className="w-full">
      {preview.usedSample ? (
        <Alert
          type="warning"
          showIcon
          message="Rendered from the built-in sample, not from a real filing."
          description="Every identifier here is fictional and every field is populated. A template that renders this correctly can still fail on a filing with an incomplete KYC record — give a filing reference above to check one."
        />
      ) : (
        <Alert
          type="info"
          showIcon
          message="Rendered from a real filing."
          description="Nothing was stored: this document exists only in this panel."
        />
      )}

      {preview.substitutions.length > 0 ? (
        <Alert
          type="error"
          showIcon
          message="Characters this format cannot represent were substituted."
          description={
            <>
              <Typography.Paragraph className="mb-1">
                The affected fields: <strong>{preview.substitutions.join(", ")}</strong>.
              </Typography.Paragraph>
              <Typography.Text type="secondary">
                The core PDF fonts carry no Bengali glyphs. The renderer replaced what it could not
                draw and reported it here rather than producing a document with silent gaps.
              </Typography.Text>
            </>
          }
        />
      ) : null}

      {preview.format === "pdf" ? (
        <object
          data={preview.objectUrl}
          type="application/pdf"
          width="100%"
          height={560}
          aria-label="Rendered PDF preview"
        >
          <Typography.Text type="secondary">
            This browser will not display a PDF inline.
          </Typography.Text>
        </object>
      ) : (
        <pre className="max-h-[560px] overflow-auto rounded bg-black/5 p-3 text-xs dark:bg-white/10">
          {preview.text}
        </pre>
      )}
    </Space>
  );
}
