import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local development proxies the API. Compose uses nginx.conf.template instead.
const apiTarget = process.env.P21_API_URL || "http://127.0.0.1:8221";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5221,
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, apiTarget]),
    ),
  },
});
