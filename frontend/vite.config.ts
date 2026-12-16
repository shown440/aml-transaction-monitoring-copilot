import { fileURLToPath, URL } from "node:url";

import react from "@vitejs/plugin-react";
// defineConfig from vitest/config, not vite: it types the `test` block
// below. Vite's own export does not know that key and rejects it.
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],

  resolve: {
    // Kept in step with tsconfig.app.json. Absolute `@/` imports only —
    // a relative path four levels deep stops being readable, and moving
    // the file silently breaks it.
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },

  server: {
    port: 5173,
    strictPort: true,
  },

  build: {
    target: "es2022",
    sourcemap: true,
    // 600 KB per chunk. The warning is the point: a chart or icon library
    // landing in the entry chunk is easy to do by accident, and CI fails
    // on total asset size so it cannot drift unnoticed.
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        // Split the heavy, rarely-changing dependencies into their own
        // chunks so a code change does not invalidate the browser's cache
        // of antd and React on every deploy.
        manualChunks: {
          "vendor-react": ["react", "react-dom", "react-router-dom"],
          "vendor-antd": ["antd", "@ant-design/icons"],
          "vendor-query": ["@tanstack/react-query"],
        },
      },
    },
  },

  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    coverage: {
      provider: "v8",
      reporter: ["text", "lcov"],
      // Only the logic worth asserting on. Chasing coverage through
      // presentational components produces tests that assert markup and
      // break on every design change.
      include: ["src/shared/utils/**", "src/shared/api/**", "src/features/**/lib/**"],
      thresholds: {
        statements: 80,
        branches: 75,
        functions: 80,
        lines: 80,
      },
    },
  },
});
