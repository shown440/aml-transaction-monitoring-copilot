/**
 * Every route path in the application, in one place.
 *
 * A path is never a string literal in a component. The reason is not
 * tidiness: a mistyped `"/alerts"` in a `<Link>` fails silently at
 * runtime and only shows up when somebody clicks it, whereas a mistyped
 * `paths.alrts` fails at compile time.
 *
 * This lives in the config layer rather than beside the route component
 * so that a screen importing a path does not pull the router — and with
 * it every lazy chunk's import statement — into its own module graph.
 * `AppShell` previously imported `paths` from the route module, which
 * made the shell and the router mutually dependent.
 *
 * Parameterised paths are functions that default to the pattern. So
 * `paths.alertDetail()` is what `<Route path>` wants and
 * `paths.alertDetail("ALT123")` is what a `<Link>` wants, from the same
 * definition — the pattern and the real URL cannot drift apart.
 */

export const paths = {
  login: "/login",
  changePassword: "/change-password",
  dashboard: "/",
  alerts: "/alerts",
  alertDetail: (alertId = ":alertId") => `/alerts/${alertId}`,
  rules: "/rules",
  watchlists: "/watchlists",
  filings: "/filings",
  screening: "/screening",
  notifications: "/notifications",
  audit: "/audit",
  users: "/users",
  demo: "/demo",
} as const;

/**
 * Routes a holder of a temporary password may still reach.
 *
 * The backend refuses every role-guarded endpoint while
 * `must_change_password` is set, so showing any other screen would render
 * a wall of 403s. See `src/features/auth/password-rotation.ts` for why
 * the window exists at all.
 */
export const passwordRotationAllowedPaths: readonly string[] = [paths.changePassword, paths.login];
