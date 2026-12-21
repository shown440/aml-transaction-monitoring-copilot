/**
 * The one place a role is checked in the UI.
 *
 * ## Frontend role guards are UX only
 *
 * This component decides what to *render*. It does not decide what is
 * *allowed*. Every endpoint re-reads the caller's role from the database
 * on every request, so someone who edits the bundle to reveal a screen
 * gets a 403 from every call that screen makes. Hiding a control is a
 * courtesy — it keeps an analyst from clicking something that was always
 * going to fail — and never a security boundary.
 *
 * ## Why a component rather than an `if`
 *
 * A raw `user.role === "admin"` scattered through the tree is impossible
 * to audit: nobody can answer "which screens does a supervisor see?"
 * without grepping. Routing every check through one component means the
 * answer is the list of `allowedRoles` props, and a role added to the
 * backend has exactly one place in the UI that needs looking at.
 *
 * Two modes, by whether `fallback` is given:
 *
 * - no `fallback` — renders the standard forbidden state. For a route.
 * - `fallback={null}` — renders nothing. For an inline control, where a
 *   full-page "not allowed" panel in place of a button would be absurd.
 */

import type { ReactNode } from "react";

import { useAuth } from "@/features/auth/AuthProvider";
import { ForbiddenState } from "@/shared/components/states";
import type { UserRole } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

interface RoleGuardProps {
  /** Roles that may see the children. Build ranked lists with `rolesAtLeast`. */
  readonly allowedRoles: readonly UserRole[];
  readonly children: ReactNode;
  /**
   * What to render instead when the role does not match. Omit it for a
   * route guard; pass `null` to hide an inline control silently.
   */
  readonly fallback?: ReactNode;
}

export function RoleGuard({ allowedRoles, children, fallback }: RoleGuardProps): ReactNode {
  const { user } = useAuth();
  const isAllowed = user !== null && allowedRoles.includes(user.role);

  if (isAllowed) return children;
  if (fallback !== undefined) return fallback;

  // The *lowest* ranked allowed role is the informative one: telling a
  // supervisor they need "admin" is useful, telling them the screen also
  // admits admins is not. `allowedRoles` is built from the rank table, so
  // its first entry is the floor.
  return <ForbiddenState requiredRole={humanise(allowedRoles[0] ?? "a higher role")} />;
}
