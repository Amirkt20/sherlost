import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = process.env.API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  define: { __VERSION__: JSON.stringify(process.env.npm_package_version) },
  server: { proxy: { "/v1": api, "/img": api } },
  build: { target: "es2022", assetsInlineLimit: 0 },
});
