// Prove dell'hub contro il server VERO (ondata 7 di M06): API, PostgreSQL con RLS e hub avviati da scripts/demo.sh, dati
// inventati creati da infrastructure/demo/semina.py. Nessuna risposta simulata. Si lanciano con scripts/ci/hub_reale.sh,
// che passa indirizzo, password e segreto TOTP della demo. Le prove scrivono: partire sempre da una demo appena creata.
import { defineConfig, devices } from "@playwright/test";

const eseguibile = process.env["HCM_CHROMIUM"];

export default defineConfig({
  testDir: "./test/reale",
  testMatch: "**/*.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env["CI"],
  reporter: [["list"]],
  outputDir: "test-results/reale",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: process.env["HCM_E2E_URL"] ?? "http://localhost:8090",
    trace: "off",
    screenshot: "off",
    video: "off",
    actionTimeout: 10_000,
    locale: "it-IT",
    timezoneId: "Europe/Rome",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], ...(eseguibile ? { launchOptions: { executablePath: eseguibile } } : {}) },
    },
  ],
});
