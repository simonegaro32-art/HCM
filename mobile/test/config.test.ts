import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Expo inserisce nel bundle release solo `process.env.EXPO_PUBLIC_*` scritto con il punto:
// con le parentesi quadre l'indirizzo del server resterebbe vuoto nell'APK.
function sorgenti(dir: string): string[] {
  return readdirSync(dir).flatMap((nome) => {
    const p = path.join(dir, nome);
    return statSync(p).isDirectory() ? sorgenti(p) : /\.(ts|tsx)$/.test(nome) ? [p] : [];
  });
}

describe("configurazione dell'indirizzo del server", () => {
  it("le variabili EXPO_PUBLIC si leggono con il punto", () => {
    const radice = path.resolve(__dirname, "..");
    const file = [...sorgenti(path.join(radice, "src")), path.join(radice, "App.tsx")];
    const errati = file.filter((f) => /process\.env\[/.test(readFileSync(f, "utf8")));
    expect(errati).toEqual([]);
    expect(readFileSync(path.join(radice, "src", "config.ts"), "utf8")).toContain(
      "process.env.EXPO_PUBLIC_HCM_API_URL",
    );
  });
});
