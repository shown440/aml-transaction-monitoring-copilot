/**
 * Routes, with lazy loading and role gates.
 *
 * Every screen past the dashboard is `React.lazy`. The audit explorer
 * pulls in the chart library and the demo runner pulls in a large result
 * renderer; loading either on first paint would make the login page pay
 * for screens most sessions never open.
 *
 * `RoleGuard` is presentation only. It decides what to *render*; the API
 * decides what is *allowed*, and re-checks the role from the database on
 * every request. Someone who edits the bundle to reveal a screen gets a
 * 403 from every call it makes.
 */

import { Spin } from "antd";
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { AppShell } from "@/app/layout/AppShell";
import { useAuth } from "@/features/auth/AuthProvider";
import { LoginPage } from "@/features/auth/LoginPage";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { ForbiddenState, NotFoundState } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import type { UserRole } from "@/shared/types/domain";

// ── Lazy screens ─────────────────────────────────────────────────────
const AlertQueuePage = lazy(async () => ({
  default: (await import("@/features/alerts/AlertQueuePage")).AlertQueuePage,
}));
const AlertDetailPage = lazy(async () => ({
  default: (await import("@/features/alerts/AlertDetailPage")).AlertDetailPage,
}));
const RulesPage = lazy(async () => ({
  default: (await import("@/features/rules/RulesPage")).RulesPage,
}));
const AuditPage = lazy(async () => ({
  default: (await import("@/features/audit/AuditPage")).AuditPage,
}));
const DemoPage = lazy(async () => ({
  default: (await import("@/features/demo/DemoPage")).DemoPage,
}));

/**
 * Named constants, so a path is never a string literal in a component.
 *
 * Exported from the route module alongside the component; splitting it
 * into its own file purely for fast refresh would be churn.
 */
// eslint-disable-next-line react-refresh/only-export-components
export const paths = {
  login: "/login",
  dashboard: "/",
  alerts: "/alerts",
  alertDetail: (alertId = ":alertId") => `/alerts/${alertId}`,
  rules: "/rules",
  audit: "/audit",
  demo: "/demo",
} as const;

function RouteFallback(): ReactNode {
  return (
    <div className="flex min-h-[40vh] items-center justify-center">
      <Spin size="large" />
    </div>
  );
}

/** Requires a session. Remembers where the user was going. */
function RequireAuth({ children }: { children: ReactNode }): ReactNode {
  const { isAuthenticated, isRestoring } = useAuth();
  const location = useLocation();

  // Render nothing while the refresh attempt settles: redirecting first
  // would bounce every page reload through the login screen.
  if (isRestoring) return <RouteFallback />;

  if (!isAuthenticated) {
    return <Navigate to={paths.login} state={{ from: location.pathname }} replace />;
  }
  return children;
}

/** UX gate. See the module docstring on where authority actually lives. */
function RoleGuard({
  minimumRole,
  children,
}: {
  minimumRole: UserRole;
  children: ReactNode;
}): ReactNode {
  const { can } = useAuth();
  if (!can(minimumRole)) return <ForbiddenState requiredRole={minimumRole.replace("_", " ")} />;
  return children;
}

export function AppRoutes(): ReactNode {
  const { isAuthenticated, isRestoring } = useAuth();

  return (
    <Routes>
      <Route
        path={paths.login}
        element={
          isRestoring ? (
            <RouteFallback />
          ) : isAuthenticated ? (
            <Navigate to={paths.dashboard} replace />
          ) : (
            <LoginPage />
          )
        }
      />

      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<DashboardPage />} />

        <Route
          path={paths.alerts}
          element={
            <Suspense fallback={<RouteFallback />}>
              <AlertQueuePage />
            </Suspense>
          }
        />
        <Route
          path={paths.alertDetail()}
          element={
            <Suspense fallback={<RouteFallback />}>
              <AlertDetailPage />
            </Suspense>
          }
        />
        <Route
          path={paths.rules}
          element={
            <Suspense fallback={<RouteFallback />}>
              <RulesPage />
            </Suspense>
          }
        />

        {features.auditExplorer ? (
          <Route
            path={paths.audit}
            element={
              <Suspense fallback={<RouteFallback />}>
                {/* Supervisor and above: an audit trail records who did
                    what, so reading it is itself privileged. */}
                <RoleGuard minimumRole="supervisor">
                  <AuditPage />
                </RoleGuard>
              </Suspense>
            }
          />
        ) : null}

        {features.demoRunner ? (
          <Route
            path={paths.demo}
            element={
              <Suspense fallback={<RouteFallback />}>
                <DemoPage />
              </Suspense>
            }
          />
        ) : null}

        <Route path="*" element={<NotFoundState />} />
      </Route>
    </Routes>
  );
}
