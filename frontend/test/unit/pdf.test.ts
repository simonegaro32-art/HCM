// Generatore PDF delle credenziali (DEC-57): struttura valida, offset xref, testo presente, escaping.
import { expect, test } from "vitest";
import { acapo, dataOraRoma, generaPdfCredenziali, nomeFilePdf, stringaPdf } from "../../src/piattaforma/pdf";

const C = { codiceAzienda: "AZ-01", username: "direzione.rossi", passwordTemporanea: "Zx9(k)\\Qw", scadenza: "2026-12-11T13:30:00+00:00" };
const testo = (b: Uint8Array) => Array.from(b, (x) => String.fromCharCode(x)).join("");

test("intestazione, trailer e fine file", () => {
  const t = testo(generaPdfCredenziali(C));
  expect(t.startsWith("%PDF-1.4\n")).toBe(true);
  expect(t.endsWith("%%EOF\n")).toBe(true);
  expect(t).toMatch(/trailer\n<< \/Size 9 \/Root 1 0 R \/Info 8 0 R >>/);
});

test("ogni voce xref punta all'inizio del suo oggetto e startxref punta alla tabella", () => {
  const t = testo(generaPdfCredenziali(C));
  const xref = Number(/startxref\n(\d+)\n%%EOF/.exec(t)?.[1]);
  expect(t.slice(xref, xref + 4)).toBe("xref");
  const voci = [...t.slice(xref).matchAll(/^(\d{10}) (\d{5}) ([nf]) $/gm)];
  expect(voci).toHaveLength(9);
  voci.slice(1).forEach((v, i) => {
    expect(v[3]).toBe("n");
    expect(t.slice(Number(v[1])).startsWith(`${i + 1} 0 obj\n`)).toBe(true);
  });
});

test("la lunghezza dichiarata del flusso coincide con i byte reali", () => {
  const t = testo(generaPdfCredenziali(C));
  const m = /\/Length (\d+) >>\nstream\n([\s\S]*)\nendstream/.exec(t);
  expect(m).not.toBeNull();
  expect(m![2]!.length).toBe(Number(m![1]));
});

test("contiene codice azienda, nome utente, password, scadenza in ora di Roma e le istruzioni", () => {
  const t = testo(generaPdfCredenziali(C));
  expect(t).toContain("(AZ-01) Tj");
  expect(t).toContain("(direzione.rossi) Tj");
  expect(t).toContain("(11/12/2026 14:30 \\(ora di Roma\\)) Tj"); // 13:30 UTC = 14:30 CET
  expect(t).toContain("cambiata");
  expect(t).toContain("Non condividere questo file");
  expect(t).toContain("distruggi il file");
  expect(t).toContain("/Encoding /WinAnsiEncoding");
  expect(t).toContain("/BaseFont /Helvetica");
});

test("parentesi e backslash della password sono protette", () => {
  expect(stringaPdf("Zx9(k)\\Qw")).toBe("(Zx9\\(k\\)\\\\Qw)");
  expect(testo(generaPdfCredenziali(C))).toContain("(Zx9\\(k\\)\\\\Qw) Tj");
});

test("accenti italiani in WinAnsi come ottali; caratteri non rappresentabili diventano «?»", () => {
  expect(stringaPdf("è à ù ò ì é")).toBe("(\\350 \\340 \\371 \\362 \\354 \\351)");
  expect(stringaPdf("€ ’")).toBe("(\\200 \\222)");
  expect(stringaPdf("日\n")).toBe("(??)");
  // Nessun byte oltre 0x7F nel file, salvo la riga di commento binario dell'intestazione.
  const corpo = generaPdfCredenziali({ ...C, username: "città" }).slice(20);
  expect(Math.max(...corpo)).toBeLessThan(128);
});

test("data in Europe/Rome con ora legale e ora solare", () => {
  expect(dataOraRoma("2026-07-01T10:00:00Z")).toBe("01/07/2026 12:00 (ora di Roma)");
  expect(dataOraRoma("2026-12-11T23:30:00Z")).toBe("12/12/2026 00:30 (ora di Roma)");
  expect(dataOraRoma("non una data")).toBe("non disponibile");
});

test("a capo e nome file sicuro", () => {
  expect(acapo("uno due tre quattro", 8)).toEqual(["uno due", "tre", "quattro"]);
  expect(nomeFilePdf("AZ 01/../x")).toBe("credenziali-primo-accesso-AZ_01_.._x.pdf");
  expect(nomeFilePdf("")).toBe("credenziali-primo-accesso-azienda.pdf");
});
