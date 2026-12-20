import type { Config } from "tailwindcss";

const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  content: ["./src/components/**/*.{ts,tsx}", "./src/app/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "var(--font-deva)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "Consolas", "monospace"],
      },
      colors: {
        paper: token("paper"),
        sheet: token("sheet"),
        band: token("band"),
        rule: token("rule"),
        ink: token("ink"),
        soft: token("soft"),
        faint: token("faint"),
        brand: token("brand"),
        "brand-ink": token("brand-ink"),
        chart: token("chart"),
        live: token("live"),
        "live-ink": token("live-ink"),
        alert: token("alert"),
      },
    },
  },
  plugins: [],
};
export default config;
