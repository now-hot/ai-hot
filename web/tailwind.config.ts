import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    letterSpacing: { normal: "0", tight: "0", wide: "0", wider: "0", widest: "0" },
    extend: {
      borderRadius: { xl: "0.5rem", "2xl": "0.5rem" },
      colors: {
        canvas: "rgb(var(--bg) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        subtle: "rgb(var(--surface-subtle) / <alpha-value>)",
        "surface-hover": "rgb(var(--surface-hover) / <alpha-value>)",
        line: "rgb(var(--border) / <alpha-value>)",
        "line-strong": "rgb(var(--border-strong) / <alpha-value>)",
        ink: "rgb(var(--text) / <alpha-value>)",
        "ink-2": "rgb(var(--text-2) / <alpha-value>)",
        "ink-3": "rgb(var(--text-3) / <alpha-value>)",
        accent: "rgb(var(--accent) / <alpha-value>)",
        "accent-fg": "rgb(var(--accent-fg) / <alpha-value>)",
        "accent-soft": "rgb(var(--accent-soft) / <alpha-value>)",
      },
      boxShadow: {
        action: "var(--shadow-action)",
        card: "rgb(var(--shadow-card) / <alpha-value>)",
        elevated: "rgb(var(--shadow-elevated) / <alpha-value>)",
      },
    },
  },
  plugins: [],
};

export default config;
