/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Cinematic dark surfaces
        ink: {
          950: "#070710",
          900: "#0b0b16",
          850: "#10101d",
          800: "#151524",
          700: "#1c1c2e",
          600: "#262640",
          500: "#33334d",
        },
        // Primary brand — electric indigo/violet (premium AI)
        brand: {
          50: "#eef1ff",
          100: "#e0e6ff",
          200: "#c6cfff",
          300: "#a3adff",
          400: "#7f82ff",
          500: "#6366f1",
          600: "#5145e5",
          700: "#4434c4",
          800: "#382d9e",
          900: "#312a7d",
        },
        // Secondary accent — cyan/teal for data + highlights
        accent: {
          400: "#22d3ee",
          500: "#06b6d4",
          600: "#0891b2",
        },
        glow: {
          violet: "#8b5cf6",
          fuchsia: "#d946ef",
          cyan: "#22d3ee",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        display: ["Sora", "Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(99,102,241,0.25), 0 8px 40px -8px rgba(99,102,241,0.45)",
        "glow-cyan": "0 0 0 1px rgba(34,211,238,0.25), 0 8px 40px -8px rgba(34,211,238,0.45)",
        card: "0 1px 2px rgba(0,0,0,0.4), 0 12px 32px -12px rgba(0,0,0,0.7)",
        "card-hover": "0 2px 4px rgba(0,0,0,0.4), 0 24px 56px -16px rgba(0,0,0,0.8)",
      },
      backgroundImage: {
        "grid-fade":
          "radial-gradient(circle at 50% 0%, rgba(99,102,241,0.18), transparent 55%)",
        "aurora":
          "radial-gradient(40% 60% at 20% 10%, rgba(139,92,246,0.22), transparent 60%), radial-gradient(40% 60% at 85% 20%, rgba(34,211,238,0.16), transparent 55%)",
      },
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(12px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        "fade-in": {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        float: {
          "0%,100%": { transform: "translateY(0)" },
          "50%": { transform: "translateY(-6px)" },
        },
        "pulse-ring": {
          "0%": { boxShadow: "0 0 0 0 rgba(34,197,94,0.45)" },
          "70%": { boxShadow: "0 0 0 6px rgba(34,197,94,0)" },
          "100%": { boxShadow: "0 0 0 0 rgba(34,197,94,0)" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.5s cubic-bezier(0.22,1,0.36,1) both",
        "fade-in": "fade-in 0.4s ease both",
        shimmer: "shimmer 1.6s infinite",
        float: "float 5s ease-in-out infinite",
        "pulse-ring": "pulse-ring 2s infinite",
      },
    },
  },
  plugins: [require("@tailwindcss/forms")],
};
