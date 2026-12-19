import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The backend serves the built app in production. In development, Vite proxies API and SSE requests to it.
const backend = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": backend },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/client/**", "src/test/**", "src/main.tsx"],
    },
  },
});
