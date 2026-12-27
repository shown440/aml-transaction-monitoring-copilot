import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "coverage", "node_modules"] },

  js.configs.recommended,
  ...tseslint.configs.strictTypeChecked,
  ...tseslint.configs.stylisticTypeChecked,

  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      ecmaVersion: 2022,
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    plugins: {
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],

      // ── Import discipline ──
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["../*", "./../*"],
              message: "Use an absolute '@/' import. Relative paths break when files move.",
            },
          ],
          paths: [
            {
              name: "axios",
              message: "Use @/shared/api/client — it handles auth, refresh and the error envelope.",
            },
          ],
        },
      ],

      // ── Financial correctness ──
      //
      // Money is handled as integer minor units (paisa) through
      // @/shared/utils/money. A bare arithmetic operator on an amount is
      // how float drift gets back in, so the helpers are the only
      // sanctioned path and these rules push callers toward them.
      "no-restricted-syntax": [
        "error",
        {
          selector:
            "BinaryExpression[operator=/^[+\\-*/]$/] > Identifier[name=/[Aa]mount(Minor)?$|[Tt]otal$|[Bb]alance$/]",
          message:
            "Do not do arithmetic on monetary values inline. Use the helpers in @/shared/utils/money so amounts stay exact integer paisa.",
        },
        {
          selector: "CallExpression[callee.object.name='localStorage'][arguments.0.value=/token/i]",
          message:
            "Never read or write tokens from localStorage in a component. Token handling lives in @/shared/api/client.",
        },
      ],

      // ── Null safety on API data ──
      "@typescript-eslint/prefer-nullish-coalescing": [
        "error",
        // `||` would swallow a legitimate 0 score or false flag, both of
        // which are meaningful values in this domain.
        { ignoreConditionalTests: true, ignoreMixedLogicalExpressions: false },
      ],
      "@typescript-eslint/strict-boolean-expressions": [
        "error",
        { allowNullableBoolean: true, allowNullableString: true, allowNumber: false },
      ],
      "eqeqeq": ["error", "always"],

      // ── Error handling ──
      //
      // A swallowed error in a compliance tool means an analyst believes
      // an action succeeded when it did not.
      "no-empty": ["error", { allowEmptyCatch: false }],
      "@typescript-eslint/no-floating-promises": "error",
      "@typescript-eslint/no-misused-promises": "error",

      // ── Keep the codebase honest about `any` ──
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/no-unsafe-assignment": "error",
      "@typescript-eslint/no-unsafe-member-access": "error",
      "@typescript-eslint/no-unsafe-call": "error",
      "@typescript-eslint/consistent-type-imports": [
        "error",
        { prefer: "type-imports", fixStyle: "separate-type-imports" },
      ],
      "@typescript-eslint/no-unused-vars": [
        "error",
        { argsIgnorePattern: "^_", varsIgnorePattern: "^_" },
      ],
    },
  },

  // Environment access is centralised so every VITE_* value is validated
  // once, at startup, instead of read ad hoc and possibly undefined.
  {
    files: ["src/**/*.{ts,tsx}"],
    ignores: ["src/shared/config/environment.ts", "src/test/**"],
    rules: {
      "no-restricted-properties": [
        "error",
        {
          object: "import",
          property: "meta",
          message: "Read configuration from @/shared/config/environment instead of import.meta.env.",
        },
      ],
    },
  },

  // The money module is the sanctioned place for monetary arithmetic —
  // it is what the `no-restricted-syntax` rule above directs callers to.
  // Applying that rule to its own implementation would only teach people
  // to scatter eslint-disable comments.
  {
    files: ["src/shared/utils/money.ts"],
    rules: { "no-restricted-syntax": "off" },
  },

  // Tests may be looser: assertions on fixtures do not need the same
  // ceremony as production code.
  {
    files: ["**/*.test.{ts,tsx}", "src/test/**/*.{ts,tsx}"],
    rules: {
      "@typescript-eslint/no-non-null-assertion": "off",
      "@typescript-eslint/no-unsafe-assignment": "off",
      "@typescript-eslint/no-unsafe-member-access": "off",
      "no-restricted-syntax": "off",
    },
  },

  // Build-time config files run in Node, not the browser.
  {
    files: ["*.config.{ts,js}"],
    ...tseslint.configs.disableTypeChecked,
  },

  // Developer tooling under scripts/ runs in Node too, and is outside the
  // TypeScript project, so the type-aware rules have nothing to read.
  // The globals are listed rather than pulled from a package: four names
  // are cheaper to read than another dependency.
  {
    files: ["scripts/**/*.{js,mjs}"],
    ...tseslint.configs.disableTypeChecked,
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "module",
      globals: { console: "readonly", process: "readonly", document: "readonly", window: "readonly" },
    },
  },
);
