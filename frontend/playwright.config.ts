// Prove dell'hub in un browser vero (L07, DEC-65): solo Chromium, senza interfaccia, contro la build servita da
// `vite preview` (eseguire prima `npm run build`). L'API e simulata nei test con page.route: nessun backend,
// nessuna rete esterna. Tracce spente salvo errore. In locale, se Chromium e gia installato altrove, si indica il
// percorso con la variabile d'ambiente HCM_CHROMIUM (mai fissato qui); in CI si installa con `playwright install`.
import { defineConfig, devices } from "@playwright/test";

const PORTA = 4173;
const eseguibile = process.env["HCM_CHROMIUM"];

export default defineConfig({
  testDir: "./test/browser",
  testMatch: "**/*.spec.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env["CI"],
  reporter: [["list"]],
  outputDir: "test-results",
  use: {
    baseURL: `http://127.0.0.1:${PORTA}`,
    trace: "retain-on-failure",
    screenshot: "off",
    video: "off",
    locale: "it-IT",
    timezoneId: "Europe/Rome",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"], ...(eseguibile ? { launchOptions: { executablePath: eseguibile } } : {}) },
    },
  ],
  webServer: {
    command: `npx vite preview --host 127.0.0.1 --port ${PORTA} --strictPort`,
    url: `http://127.0.0.1:${PORTA}`,
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
