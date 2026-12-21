/**
 * Tests for the one place the UI checks a role.
 *
 * Worth testing carefully despite being presentation only: the failure
 * mode is not a security hole — the API refuses the call regardless — but
 * a guard that is wrong in the permissive direction shows an analyst a
 * screen of 403s, and one that is wrong in the strict direction hides a
 * screen from somebody entitled to it, which looks like a broken build.
 */

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RoleGuard } from "@/shared/components/RoleGuard";
import type { User, UserRole } from "@/shared/types/domain";
import { rolesAtLeast } from "@/shared/types/domain";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

function signedInAs(role: UserRole | null): void {
  const user: User | null =
    role === null
      ? null
      : {
          user_id: "USR1",
          email: "someone@example.com",
          full_name: "A Person",
          role,
          is_active: true,
          created_at: "2026-01-01T00:00:00Z",
          last_login_at: null,
          must_change_password: false,
          is_locked: false,
        };
  useAuthMock.mockReturnValue({ user });
}

describe("RoleGuard", () => {
  it("renders the children for an allowed role", () => {
    signedInAs("admin");

    render(
      <RoleGuard allowedRoles={rolesAtLeast("admin")}>
        <p>User administration</p>
      </RoleGuard>,
    );

    expect(screen.getByText("User administration")).toBeInTheDocument();
  });

  it("admits every role ranked above the floor", () => {
    // The ranked list is the point: a compliance officer outranks a
    // supervisor, and writing the lists by hand is how that gets missed.
    signedInAs("compliance_officer");

    render(
      <RoleGuard allowedRoles={rolesAtLeast("supervisor")}>
        <p>Audit trail</p>
      </RoleGuard>,
    );

    expect(screen.getByText("Audit trail")).toBeInTheDocument();
  });

  it("shows the forbidden state for a role below the floor", () => {
    signedInAs("analyst");

    render(
      <RoleGuard allowedRoles={rolesAtLeast("admin")}>
        <p>User administration</p>
      </RoleGuard>,
    );

    expect(screen.queryByText("User administration")).not.toBeInTheDocument();
    // Names the floor, not the whole list — "you need admin" is useful,
    // "you need one of admin" is not.
    expect(screen.getByText(/admin/i)).toBeInTheDocument();
  });

  it("renders the fallback instead, when one is given", () => {
    signedInAs("analyst");

    render(
      <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={<p>nothing here</p>}>
        <button type="button">Create user</button>
      </RoleGuard>,
    );

    expect(screen.queryByRole("button", { name: "Create user" })).not.toBeInTheDocument();
    expect(screen.getByText("nothing here")).toBeInTheDocument();
  });

  it("refuses when there is no session at all", () => {
    signedInAs(null);

    render(
      <RoleGuard allowedRoles={rolesAtLeast("analyst")} fallback={<p>signed out</p>}>
        <p>Alert queue</p>
      </RoleGuard>,
    );

    expect(screen.queryByText("Alert queue")).not.toBeInTheDocument();
  });
});
