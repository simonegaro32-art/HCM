/// <reference types="vitest/config" />
// Hub web HCM (W-ARC-003; HCM-05 REQ-ARC-003): SPA React + TypeScript con Vite, niente SSR.
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const tipi = fileURLToPath(new URL("../packages/api-types/schema.d.ts", import.meta.url));

// Solo per la demo locale e le prove contro il server vero: `vite preview` inoltra /api, cosi hub e API hanno la stessa origine.
const apiInterna = process.env["HCM_API_INTERNA"];

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@hcm/api-types": tipi } },
  ...(apiInterna ? { preview: { proxy: { "/api": { target: apiInterna, changeOrigin: false } } } } : {}),
  build: { sourcemap: false, target: "es2022" },
  test: {
    projects: [
      { extends: true, test: { name: "unit", environment: "jsdom", include: ["test/unit/**/*.test.{ts,tsx}"], setupFiles: ["test/unit/impostazioni.ts"], testTimeout: 15000 } },
      // Contro l'API vera (prova compose): HCM_API_URL, es. http://127.0.0.1:18000
      { extends: true, test: { name: "integrazione", environment: "node", include: ["test/integrazione/**/*.test.ts"] } },
    ],
  },
});
