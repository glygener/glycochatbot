import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const API_URL = process.env.GLYGEN_CHATBOT_API_URL || "http://127.0.0.1:8000";

// Does in development what nginx does on a server (nginx/default.conf.template).
const pageToken = {
  name: "page-token",
  apply: "serve",
  transformIndexHtml: (html) =>
    html.replace('name="chatbot-token" content=""', `name="chatbot-token" content="${process.env.INTERFACE_TOKEN || ""}"`),
};

export default defineConfig({
  // Relative addresses, so the app works at the root of a site and under a path (/glycochat/).
  base: "./",
  // Files are named .js, as in glygen-frontend, and may contain JSX.
  plugins: [react({ include: /\/src\/.*\.js$/ }), pageToken],
  esbuild: { loader: "jsx", include: /\/src\/.*\.js$/, exclude: [] },
  optimizeDeps: { esbuildOptions: { loader: { ".js": "jsx" } } },
  server: { port: 5173, proxy: { "/chatbot_api": { target: API_URL, timeout: 300000 } } },
  test: { environment: "jsdom", globals: true, include: ["src/**/*.test.js"] },
});
