// Genera il progetto Android nativo dal modello fissato in package-lock
// (expo-template-bare-minimum), senza scaricare modelli dalla rete.
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";

const radice = path.dirname(new URL(import.meta.url).pathname);
const modello = path.join(radice, "node_modules", "expo-template-bare-minimum");
const { version } = JSON.parse(readFileSync(path.join(modello, "package.json"), "utf8"));
const destinazione = path.join(radice, ".expo", "modello");
mkdirSync(destinazione, { recursive: true });
execFileSync("npm", ["pack", modello, "--pack-destination", destinazione, "--ignore-scripts", "--offline"], { stdio: "inherit" });
const archivio = path.join(destinazione, `expo-template-bare-minimum-${version}.tgz`);
execFileSync(
  "npx",
  ["--no-install", "expo", "prebuild", "--platform", "android", "--no-install", "--clean", "--template", archivio],
  { stdio: "inherit", cwd: radice, env: { ...process.env, CI: "1", EXPO_NO_TELEMETRY: "1" } },
);
