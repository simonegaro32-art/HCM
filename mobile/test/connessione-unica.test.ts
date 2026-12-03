import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Il DB è cifrato con PRAGMA key sulla connessione aperta da apriDatabase(). Le API di expo-sqlite
// che aprono una connessione nuova (senza chiave) fanno fallire l'app con "file is not a database"
// (difetto trovato dal titolare sull'emulatore, 2026-12-03). Questo controllo impedisce di reintrodurle.
const VIETATE = ["withExclusiveTransactionAsync", "useNewConnection", "openDatabaseSync"];

function sorgenti(cartella: string): string[] {
  return readdirSync(cartella).flatMap((nome) => {
    const percorso = path.join(cartella, nome);
    return statSync(percorso).isDirectory() ? sorgenti(percorso) : /\.tsx?$/.test(nome) ? [percorso] : [];
  });
}

describe("una sola connessione al DB cifrato", () => {
  const radice = path.resolve(__dirname, "..");
  const file = [...sorgenti(path.join(radice, "src")), path.join(radice, "App.tsx")];

  it("trova i sorgenti", () => {
    expect(file.some((f) => f.endsWith("database.ts"))).toBe(true);
  });

  it.each(VIETATE)("nessun uso di %s", (api) => {
    const usi = file.filter((f) =>
      readFileSync(f, "utf8")
        .split("\n")
        .some((riga) => riga.includes(api) && !riga.trimStart().startsWith("//") && !riga.trimStart().startsWith("*")),
    );
    expect(usi).toEqual([]);
  });

  it("openDatabaseAsync usato solo in database.ts", () => {
    const usi = file.filter((f) => readFileSync(f, "utf8").includes("openDatabaseAsync"));
    expect(usi.map((f) => path.basename(f))).toEqual(["database.ts"]);
  });
});
