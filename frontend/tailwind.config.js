/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Source Sans 3"', "Segoe UI", "sans-serif"],
      },
      colors: {
        ink: "#14202b",
        mist: "#f3f5f7",
        line: "#e4e8ee",
        pine: "#0f5c56",
      },
      boxShadow: {
        card: "0 1px 2px rgba(20, 32, 43, 0.04), 0 8px 24px rgba(20, 32, 43, 0.04)",
      },
    },
  },
  plugins: [],
};
