// Generatore PDF minimale per le credenziali del primo accesso (W-CFG-001, DEC-57). Modulo puro: nessuna rete,
// nessuna memoria persistente. PDF 1.4 con una pagina A4 di solo testo, font standard Helvetica e Courier
// (nessun font incorporato), codifica WinAnsi per gli accenti italiani. Nessuna libreria esterna (DEC-16).

export interface CredenzialiPrimoAccesso {
  codiceAzienda: string;
  username: string;
  passwordTemporanea: string;
  /** Istante di scadenza, ISO 8601 con fuso (arriva dal server). */
  scadenza: string;
}

// Caratteri cp1252 fuori da Latin-1 (0x80-0x9F): quelli che i testi italiani possono contenere.
const WIN_ANSI_EXTRA: Record<string, number> = {
  "€": 0x80, "‚": 0x82, "„": 0x84, "…": 0x85, "‘": 0x91, "’": 0x92, "“": 0x93, "”": 0x94, "•": 0x95, "–": 0x96, "—": 0x97,
};

/** Un carattere in un byte WinAnsi; ciò che non è rappresentabile diventa «?» (mai un byte fuori codifica). */
function byteWinAnsi(c: string): number {
  const cod = c.codePointAt(0) ?? 0x3f;
  const extra = WIN_ANSI_EXTRA[c];
  if (extra !== undefined) return extra;
  if ((cod >= 0x20 && cod <= 0x7e) || (cod >= 0xa0 && cod <= 0xff)) return cod;
  return 0x3f;
}

/** Stringa PDF letterale tra parentesi: escape di backslash e parentesi, ottali per i byte non ASCII. */
export function stringaPdf(testo: string): string {
  let fuori = "";
  for (const c of testo) {
    const b = byteWinAnsi(c);
    if (c === "\\" || c === "(" || c === ")") fuori += `\\${c}`;
    else if (b >= 0x80) fuori += `\\${b.toString(8).padStart(3, "0")}`;
    else fuori += String.fromCharCode(b);
  }
  return `(${fuori})`;
}

/** Data e ora leggibili in Europe/Rome, es. «11/12/2026 14:30 (ora di Roma)». */
export function dataOraRoma(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "non disponibile";
  const parti = new Intl.DateTimeFormat("it-IT", {
    timeZone: "Europe/Rome", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(d);
  const v = (t: string) => parti.find((p) => p.type === t)?.value ?? "";
  return `${v("day")}/${v("month")}/${v("year")} ${v("hour")}:${v("minute")} (ora di Roma)`;
}

type Font = "F1" | "F2" | "F3"; // Helvetica, Helvetica-Bold, Courier
interface Riga { testo: string; font: Font; corpo: number; dopo: number }

/** Va a capo sulle parole, con un massimo di caratteri per riga (stima prudente per Helvetica). */
export function acapo(testo: string, massimo: number): string[] {
  const righe: string[] = [];
  let corrente = "";
  for (const parola of testo.split(/\s+/).filter(Boolean)) {
    if (corrente && corrente.length + 1 + parola.length > massimo) {
      righe.push(corrente);
      corrente = parola;
    } else {
      corrente = corrente ? `${corrente} ${parola}` : parola;
    }
  }
  if (corrente) righe.push(corrente);
  return righe;
}

function righeDocumento(c: CredenzialiPrimoAccesso): Riga[] {
  const righe: Riga[] = [{ testo: "HomeCare Management", font: "F2", corpo: 11, dopo: 6 }, { testo: "Credenziali del primo accesso", font: "F2", corpo: 18, dopo: 18 }];
  const campo = (etichetta: string, valore: string) => {
    righe.push({ testo: etichetta, font: "F1", corpo: 10, dopo: 2 }, { testo: valore, font: "F3", corpo: 14, dopo: 12 });
  };
  campo("Codice azienda", c.codiceAzienda);
  campo("Nome utente", c.username);
  campo("Password temporanea", c.passwordTemporanea);
  campo("Valida fino a (72 ore dalla creazione)", dataOraRoma(c.scadenza));
  righe.push({ testo: "Come fare il primo accesso", font: "F2", corpo: 12, dopo: 6 });
  const istruzioni = [
    "1. Apri l'hub di HomeCare Management ed entra con codice azienda, nome utente e password temporanea riportati sopra.",
    "2. Al primo accesso la password va cambiata: scegline una nuova, solo tua.",
    "3. Se la scadenza è passata senza accesso, chiedi al gestore della piattaforma una nuova password temporanea.",
    "4. Non condividere questo file e non inoltrarlo per posta o messaggi.",
    "5. Dopo l'uso distruggi il file: eliminalo dal computer e dal cestino, e se l'hai stampato distruggi la copia.",
  ];
  for (const i of istruzioni) {
    const parti = acapo(i, 82);
    parti.forEach((r, n) => righe.push({ testo: n ? `   ${r}` : r, font: "F1", corpo: 11, dopo: n === parti.length - 1 ? 6 : 0 }));
  }
  return righe;
}

/** Costruisce il PDF e lo restituisce come byte. Ogni oggetto ha il suo offset nella tabella xref. */
export function generaPdfCredenziali(c: CredenzialiPrimoAccesso): Uint8Array {
  const margineSx = 56;
  let y = 842 - 72;
  const flusso: string[] = [];
  for (const r of righeDocumento(c)) {
    flusso.push(`BT /${r.font} ${r.corpo} Tf ${margineSx} ${y.toFixed(1)} Td ${stringaPdf(r.testo)} Tj ET`);
    y -= r.corpo * 1.35 + r.dopo;
  }
  const contenuto = flusso.join("\n");
  const font = (nome: string) => `<< /Type /Font /Subtype /Type1 /BaseFont /${nome} /Encoding /WinAnsiEncoding >>`;
  // Il contenuto e già ASCII con ottali: lunghezza in byte = lunghezza in caratteri.
  const oggetti = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> /Contents 4 0 R >>",
    `<< /Length ${contenuto.length} >>\nstream\n${contenuto}\nendstream`,
    font("Helvetica"),
    font("Helvetica-Bold"),
    font("Courier"),
    "<< /Title (Credenziali del primo accesso) /Producer (HCM hub) >>",
  ];
  let testo = "%PDF-1.4\n%âãÏÓ\n";
  const offset: number[] = [];
  oggetti.forEach((o, i) => {
    offset.push(testo.length);
    testo += `${i + 1} 0 obj\n${o}\nendobj\n`;
  });
  const xref = testo.length;
  testo += `xref\n0 ${oggetti.length + 1}\n0000000000 65535 f \n`;
  for (const o of offset) testo += `${String(o).padStart(10, "0")} 00000 n \n`;
  testo += `trailer\n<< /Size ${oggetti.length + 1} /Root 1 0 R /Info 8 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  // Tutti i caratteri sono < 256: un carattere = un byte.
  return Uint8Array.from(testo, (ch) => ch.charCodeAt(0));
}

/** Nome file sicuro: solo lettere, cifre, punto, trattino e sottolineato. */
export function nomeFilePdf(codiceAzienda: string): string {
  const pulito = codiceAzienda.replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 40) || "azienda";
  return `credenziali-primo-accesso-${pulito}.pdf`;
}

/** Avvia il download nel browser (solo lato client). L'URL temporaneo si revoca subito dopo. */
export function scaricaPdf(byte: Uint8Array, nomeFile: string): void {
  const url = URL.createObjectURL(new Blob([byte as BlobPart], { type: "application/pdf" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = nomeFile;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
