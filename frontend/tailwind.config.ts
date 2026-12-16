import type { Config } from "tailwindcss";

/**
 * Tailwind handles layout and spacing only. Ant Design owns the
 * interactive components — buttons, tables, modals, forms — so the two do
 * not compete over the same element.
 *
 * Every colour resolves to a CSS custom property set from `frontend/.env`
 * (see ThemeProvider), which is what lets a rebrand be an environment
 * change rather than a search-and-replace through the styles.
 */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        brand: {
          DEFAULT: "var(--brand-primary)",
          hover: "var(--brand-primary-hover)",
          accent: "var(--brand-accent)",
        },
        risk: {
          low: "var(--risk-low)",
          medium: "var(--risk-medium)",
          high: "var(--risk-high)",
          critical: "var(--risk-critical)",
        },
        ink: "var(--text-ink)",
        slate: "var(--text-slate)",
        soft: "var(--bg-soft)",
        panel: "var(--bg-panel)",
        hairline: "var(--border-hairline)",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      borderRadius: {
        brand: "var(--radius-brand)",
      },
      boxShadow: {
        soft: "0 1px 2px rgb(0 0 0 / 0.04), 0 4px 12px rgb(0 0 0 / 0.06)",
      },
    },
  },
  // antd ships its own reset; Tailwind's preflight would fight it.
  corePlugins: { preflight: false },
  plugins: [],
} satisfies Config;
