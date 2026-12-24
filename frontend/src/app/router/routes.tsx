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
 *
 * The guard itself lives in `@/shared/components/RoleGuard` rather than
 * here, so an inline control can be gated by the same component the
 * routes use — one definition, and one list of who may see what.
 */

import { Spin } from "antd";
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { AppShell } from "@/app/layout/AppShell";
import { useAuth } from "@/features/auth/AuthProvider";
import { LoginPage } from "@/features/auth/LoginPage";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { NotFoundState } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import { paths } from "@/shared/config/paths";
import { rolesAtLeast } from "@/shared/types/domain";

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
const WatchlistsPage = lazy(async () => ({
  default: (await import("@/features/watchlists/WatchlistsPage")).WatchlistsPage,
}));
const FilingsPage = lazy(async () => ({
  default: (await import("@/features/filings/FilingsPage")).FilingsPage,
}));
const ScreeningPage = lazy(async () => ({
  default: (await import("@/features/screening/ScreeningPage")).ScreeningPage,
}));
const NotificationsPage = lazy(async () => ({
  default: (await import("@/features/notifications/NotificationsPage")).NotificationsPage,
}));
const AuditPage = lazy(async () => ({
  default: (await import("@/features/audit/AuditPage")).AuditPage,
}));
const UserAdminPage = lazy(async () => ({
  default: (await import("@/features/users/UserAdminPage")).UserAdminPage,
}));
const DemoPage = lazy(async () => ({
  default: (await import("@/features/demo/DemoPage")).DemoPage,
}));
const ChangePasswordPage = lazy(async () => ({
  default: (await import("@/features/auth/ChangePasswordPage")).ChangePasswordPage,
}));

function RouteFallback(): ReactNode {
  return (
    <div className="flex min-h-[40vh] items-center justify-center">
      <Spin size="large" />
    </div>
  );
}

/**
 * Requires a session, and a password only its owner knows.
 *
 * The second half is the forced-rotation gate. An account flagged
 * `must_change_password` is holding a credential somebody else issued, so
 * the backend admits the session but refuses every role-guarded endpoint.
 * Letting such a session render the shell would show a sidebar whose every
 * link produces a 403, so it is redirected to the one screen that can end
 * the condition.
 *
 * Remembers where the user was going, so sign-in returns them there.
 */
function RequireAuth({ children }: { children: ReactNode }): ReactNode {
  const { user, isAuthenticated, isRestoring } = useAuth();
  const location = useLocation();

  // Render nothing while the refresh attempt settles: redirecting first
  // would bounce every page reload through the login screen.
  if (isRestoring) return <RouteFallback />;

  if (!isAuthenticated) {
    return <Navigate to={paths.login} state={{ from: location.pathname }} replace />;
  }

  if (user?.must_change_password === true && location.pathname !== paths.changePassword) {
    return <Navigate to={paths.changePassword} replace />;
  }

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

      {/* Outside the shell on purpose: a forced rotation must not show
          navigation to screens the server is refusing, and a voluntary
          change reads better as a focused form. */}
      <Route
        path={paths.changePassword}
        element={
          <RequireAuth>
            <Suspense fallback={<RouteFallback />}>
              <ChangePasswordPage />
            </Suspense>
          </RequireAuth>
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
        <Route
          path={paths.watchlists}
          element={
            <Suspense fallback={<RouteFallback />}>
              {/* Analyst and above. Reading which list raised a match is
                  part of clearing the case; the write endpoints behind
                  this screen enforce their own, higher floors. */}
              <RoleGuard allowedRoles={rolesAtLeast("analyst")}>
                <WatchlistsPage />
              </RoleGuard>
            </Suspense>
          }
        />
        <Route
          path={paths.filings}
          element={
            <Suspense fallback={<RouteFallback />}>
              {/* Analyst and above. Drafting a filing is an analyst's job;
                  approving one, recording a transmission and editing a
                  template each enforce their own, higher floors behind
                  this screen. */}
              <RoleGuard allowedRoles={rolesAtLeast("analyst")}>
                <FilingsPage />
              </RoleGuard>
            </Suspense>
          }
        />
        <Route
          path={paths.screening}
          element={
            <Suspense fallback={<RouteFallback />}>
              {/* Every role may screen a batch, which is what the API
                  requires too — the engine is the product, and reading
                  its verdict is not a privileged act. */}
              <RoleGuard allowedRoles={rolesAtLeast("analyst")}>
                <ScreeningPage />
              </RoleGuard>
            </Suspense>
          }
        />

        <Route
          path={paths.notifications}
          element={
            <Suspense fallback={<RouteFallback />}>
              {/* Compliance officer and above. Where a critical alert is
                  escalated is oversight information rather than a
                  setting; every write behind this screen needs an
                  administrator, enforced by the API rather than by this
                  guard. */}
              <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")}>
                <NotificationsPage />
              </RoleGuard>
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
                <RoleGuard allowedRoles={rolesAtLeast("supervisor")}>
                  <AuditPage />
                </RoleGuard>
              </Suspense>
            }
          />
        ) : null}

        <Route
          path={paths.users}
          element={
            <Suspense fallback={<RouteFallback />}>
              {/* Administrators only. Creating accounts and changing roles
                  is how someone would grant themselves authority, so this
                  is the narrowest gate in the application. */}
              <RoleGuard allowedRoles={rolesAtLeast("admin")}>
                <UserAdminPage />
              </RoleGuard>
            </Suspense>
          }
        />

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
