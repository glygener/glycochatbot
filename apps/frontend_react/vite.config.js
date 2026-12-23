import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const API_URL = process.env.API_URL || "http://127.0.0.1:8000";
const UI_MODE = process.env.CHAT_UI_MODE || "page";

// nginx answers /config.json in Docker (nginx/default.conf.template); this does it for `npm start`.
const runtimeConfig = {
  name: "runtime-config",
  configureServer(server) {
    server.middlewares.use("/config.json", (_req, res) => {
      res.setHeader("Content-Type", "application/json");
      res.end(JSON.stringify({ uiMode: UI_MODE }));
    });
  },
};

export default defineConfig({
  // Files are named .js, as in glygen-frontend, and may contain JSX.
  plugins: [react({ include: /\/src\/.*\.js$/ }), runtimeConfig],
  esbuild: { loader: "jsx", include: /\/src\/.*\.js$/, exclude: [] },
  optimizeDeps: { esbuildOptions: { loader: { ".js": "jsx" } } },
  server: { port: 5173, proxy: { "/api": { target: API_URL, timeout: 300000 } } },
  test: { environment: "jsdom", globals: true, include: ["src/**/*.test.js"] },
});
