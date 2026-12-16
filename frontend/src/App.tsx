/**
 * Provider composition.
 *
 * Order matters and is not arbitrary: the theme wraps everything so antd
 * tokens exist before any component renders, the query client sits above
 * auth because the auth provider issues queries, and the router is
 * innermost so a route can use all three.
 */

import { QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp } from "antd";
import { useState, type ReactNode } from "react";
import { BrowserRouter } from "react-router-dom";

import { ThemeProvider } from "@/app/providers/ThemeProvider";
import { AppRoutes } from "@/app/router/routes";
import { AuthProvider } from "@/features/auth/AuthProvider";
import { createQueryClient } from "@/shared/api/query-client";
import { features } from "@/shared/config/environment";

export function App(): ReactNode {
  // Created once in state, not at module scope: a module-level client is
  // shared between tests and leaks cache from one case into the next.
  const [queryClient] = useState(createQueryClient);

  return (
    <ThemeProvider>
      {/* antd's App supplies the message and notification contexts, so
          components use the hook-based API rather than the static one —
          the static version renders outside the ConfigProvider and
          silently ignores the theme. */}
      <AntApp>
        <QueryClientProvider client={queryClient}>
          <AuthProvider>
            <BrowserRouter>
              <AppRoutes />
            </BrowserRouter>
          </AuthProvider>
          {features.devtools ? <QueryDevtools /> : null}
        </QueryClientProvider>
      </AntApp>
    </ThemeProvider>
  );
}

/**
 * Devtools, behind a flag and lazily imported.
 *
 * A static import would put the whole devtools bundle into production
 * even when the flag is off, because the import is evaluated regardless
 * of whether the component renders.
 */
function QueryDevtools(): ReactNode {
  const [Devtools, setDevtools] = useState<React.ComponentType | null>(null);

  if (Devtools === null) {
    void import("@tanstack/react-query-devtools").then((module) => {
      setDevtools(() => () => <module.ReactQueryDevtools initialIsOpen={false} />);
    });
    return null;
  }
  return <Devtools />;
}
