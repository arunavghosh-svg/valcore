import type { Config } from "tailwindcss";
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "Segoe UI", "sans-serif"] },
      colors: {
        brand: { 50: "#eef5fe", 100: "#cce3fd", 500: "#257de0", 600: "#1b64be", 700: "#0f4a96", 900: "#0b1f3a" },
        status: { good: "#0aac23", warning: "#fbb315", serious: "#f18a59", critical: "#dc3c3d" },
      },
    },
  },
  plugins: [],
} satisfies Config;
