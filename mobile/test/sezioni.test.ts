import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// CA-APP-001-01 (cinque sezioni nel dock, si apre sull'Agenda), CA-APP-006-01 e CA-APP-012-01 (nessuna statistica a chi lavora).
// Si leggono i sorgenti: le schermate vere si provano sull'emulatore (scripts/ci/android_emulatore.sh).
const src = path.resolve(__dirname, "..", "src");
const leggi = (file: string) => readFileSync(path.join(src, file), "utf8");

function sorgenti(cartella: string): string[] {
  return readdirSync(cartella).flatMap((nome) => {
    const p = path.join(cartella, nome);
    return statSync(p).isDirectory() ? sorgenti(p) : /\.tsx?$/.test(nome) ? [p] : [];
  });
}

describe("sezioni dell'app", () => {
  it("cinque sezioni nel dock, tutte aperte da una voce, e si comincia dall'Agenda", () => {
    const testo = leggi("schermate/Principale.tsx");
    const elenco = /const SEZIONI = (\[[^\]]+\]) as const/.exec(testo)?.[1];
    const sezioni = JSON.parse(elenco ?? "[]") as string[];
    expect(sezioni).toEqual(["Agenda", "Mappa", "Checklist", "Chat", "Profilo"]);
    expect(testo).toContain('useState<Sezione>("Agenda")');
    for (const s of sezioni) expect(testo, s).toMatch(new RegExp(`<${s}(Con)? `));
  });

  it("nessuna statistica, classifica o obiettivo per chi lavora, e nessuna chiamata alle statistiche", () => {
    const vietate = /statistic|produttivit|\bclassific(a|he)\b|rendiment|performance|obiettiv|punteggi|puntualit|\/reporting\//i;
    const orologio = /\(globalThis as \{ performance\?: .*\)\.performance;/g; // l'orologio monotono del telefono, non un giudizio
    const senzaCommenti = (testo: string) => testo.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|\s)\/\/.*$/gm, "").replace(orologio, "");
    const file = sorgenti(src);
    expect(file.length).toBeGreaterThan(40);
    expect(file.filter((f) => vietate.test(senzaCommenti(readFileSync(f, "utf8"))))).toEqual([]);
    expect(vietate.test('<Text>Le tue statistiche</Text>')).toBe(true); // il controllo vede ciò che cerca
  });
});
