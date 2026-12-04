import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";

export default tseslint.config(
  {
    ignores: [
      "dist",
      "node_modules",
      // Pre-existing untouched Safeguard files
      "src/App.tsx",
      "src/components/ActivityPanel.tsx",
      "src/components/ActivityPanel.test.tsx",
      "src/components/ConfirmationCard.tsx",
      "src/components/ConfirmationCard.test.tsx",
      "src/components/MicrophoneButton.tsx",
      "src/components/MicrophoneButton.test.tsx",
    ],
  },
  {
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      ecmaVersion: 2020,
    },
    plugins: {
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": [
        "warn",
        { allowConstantExport: true },
      ],
    },
  }
);
