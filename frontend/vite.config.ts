import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const panel = "http://127.0.0.1:8765";

export default defineConfig({
  base: "/app/",
  plugins: [react()],
  // O painel (FastAPI) serve esta pasta em /app.
  build: { outDir: "../src/night_shift/web/dist", emptyOutDir: true },
  server: { proxy: { "/api": panel } },
  test: { environment: "jsdom", globals: true },
});
