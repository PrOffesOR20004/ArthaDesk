import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      colors: {
        terminal: {
          bg: "#090C12",
          surface: "#10151F",
          elevated: "#161D2B",
          border: "#1F293B",
        },
      },
    },
  },
  plugins: [],
};

export default config;
