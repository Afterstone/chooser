import { defineConfig } from "@hey-api/openapi-ts";

// Generates the typed API client and TanStack Query options from the backend's OpenAPI spec.
export default defineConfig({
  input: "../backend/openapi.json",
  output: "src/client",
  plugins: ["@hey-api/client-fetch", "@tanstack/react-query"],
});
