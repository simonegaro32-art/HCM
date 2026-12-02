import { defineConfig } from "vitest/config";

// Solo logica TypeScript pura (coda di sincronizzazione): nessun modulo nativo.
export default defineConfig({
  test: {
    include: ["test/**/*.test.ts"],
    environment: "node",
  },
});
