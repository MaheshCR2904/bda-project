import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        gis: {
          bg: "#090d16",
          surface: "#0f1624",
          panel: "#141d2e",
          elevated: "#1a253b",
          border: "#24324d",
          text: "#e6edf7",
          muted: "#8ea0bf",
          subtle: "#5f7293",
          accent: "#38bdf8",
          thermal: "#f97316",
          vegetation: "#22c55e",
          warning: "#eab308",
          danger: "#ef4444",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "Consolas", "monospace"],
      },
      boxShadow: {
        panel: "0 10px 30px -12px rgba(0, 0, 0, 0.55)",
      },
    },
  },
  plugins: [],
};

export default config;
