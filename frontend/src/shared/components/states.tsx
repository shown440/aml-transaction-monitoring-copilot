/**
 * Loading, error and empty states.
 *
 * Every data view renders all three. A view that only handles the happy
 * path shows a blank panel when a request fails, and a blank panel in a
 * compliance queue reads as "no alerts" — which is the most dangerous
 * thing this UI could imply.
 */

import { ReloadOutlined } from "@ant-design/icons";
import { Alert, Button, Empty, Result, Skeleton, Space, Typography } from "antd";
import type { ReactNode } from "react";

import { ApiError } from "@/shared/api/client";

/** Table-shaped skeleton, so the layout does not jump when data lands. */
export function TableSkeleton({ rows = 6 }: { rows?: number }): ReactNode {
  return (
    <div className="flex flex-col gap-3 p-4">
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} active paragraph={{ rows: 1, width: "100%" }} title={false} />
      ))}
    </div>
  );
}

export function PanelSkeleton(): ReactNode {
  return <Skeleton active paragraph={{ rows: 4 }} />;
}

/**
 * A failed request, with a retry and the request id.
 *
 * The request id is shown because it is the handle that finds every log
 * line for the failure — far more useful to whoever is asked to
 * investigate than a screenshot of the message.
 */
export function ErrorState({
  error,
  onRetry,
  title = "Could not load this data",
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
}): ReactNode {
  const apiError = error instanceof ApiError ? error : null;
  const description = apiError?.message ?? "An unexpected error occurred.";

  return (
    <Alert
      type={apiError?.isForbidden === true ? "warning" : "error"}
      showIcon
      message={apiError?.isForbidden === true ? "Not permitted" : title}
      description={
        <Space direction="vertical" size="small" className="w-full">
          <Typography.Text>{description}</Typography.Text>

          {apiError?.requestId !== undefined ? (
            <Typography.Text type="secondary" className="font-mono text-xs">
              Request ID: {apiError.requestId}
            </Typography.Text>
          ) : null}

          {/* Retry is offered only where it could help. A 403 will fail
              identically however many times it is tried. */}
          {onRetry !== undefined && apiError?.isRetryable !== false ? (
            <Button size="small" icon={<ReloadOutlined />} onClick={onRetry}>
              Try again
            </Button>
          ) : null}
        </Space>
      }
    />
  );
}

/** Nothing to show — distinct from "something went wrong". */
export function EmptyState({
  description = "Nothing to show",
  action,
}: {
  description?: string;
  action?: ReactNode;
}): ReactNode {
  return (
    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={description}>
      {action}
    </Empty>
  );
}

/** Role-gated screen. Explains the requirement rather than 404-ing. */
export function ForbiddenState({ requiredRole }: { requiredRole: string }): ReactNode {
  return (
    <Result
      status="403"
      title="Not permitted"
      subTitle={`This screen is available to the ${requiredRole} role and above. Your role does not include it.`}
    />
  );
}

export function NotFoundState({ what = "page" }: { what?: string }): ReactNode {
  return (
    <Result status="404" title="Not found" subTitle={`That ${what} does not exist.`} />
  );
}
