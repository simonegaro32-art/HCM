// File nei messaggi e negli annunci (W-CHT-003, W-CHT-010; UI-CHT-03; DEC-181…184). Si caricano appena scelti; un messaggio parte solo
// quando il server li dice tutti pronti, cioè dopo il controllo antivirus. Che cosa si può aprire lo decide il server, ogni volta.
import type { components } from "@hcm/api-types";
import type { Luogo } from "../hub/api";
import { prova, type Esito, type Problema } from "../operatori/api";

type S = components["schemas"];
export type FileAllegato = S["FilAllegato"];
export type Caricato = S["FilCaricato"];
/** Aiuti locali: decide il server. */
export const MASSIMI = 5;
export const MAX_BYTE = 10 * 1024 * 1024;
export const RICONTROLLO_MS = 5_000;
const TIPI: Record<string, string> = {
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
};
export const ACCETTA = Object.keys(TIPI).map((e) => `.${e}`).join(",");
export const AIUTO_FILE = "Foto JPG o PNG, PDF, Word (.docx) o Excel (.xlsx): al più 5, di 10 MB l'uno. Dalle foto si toglie il luogo dello scatto. Non allegare documenti sulla salute dei pazienti.";

/** Dal nome: il tipo detto dal browser cambia da un computer all'altro. */
export const tipoDi = (nome: string): string | undefined => TIPI[/\.([a-z]+)$/i.exec(nome)?.[1]?.toLowerCase() ?? ""];

/** `carico`: in viaggio. `verifica`: arrivato, il controllo antivirus non è finito. */
export interface Voce { id: string; nome: string; byte: number; stato: "carico" | "verifica" | "pronto" | "errore"; errore?: string; /** Riprovare può servire. */ riprova?: boolean }
export const leggiVoci = (testo: string): Voce[] => (testo ? (JSON.parse(testo) as Voce[]) : []);

const dove = ({ tenantId, siteId }: Pick<Luogo, "tenantId" | "siteId">) => ({ tenant_id: tenantId, site_id: siteId });
const RADICE = "/api/v1/tenants/{tenant_id}/sites/{site_id}/files";

export const caricaFile = (l: Luogo, id: string, nome: string, contenuto: Blob): Promise<Esito<Caricato>> =>
  prova<Caricato>(async () => {
    const byte = await contenuto.arrayBuffer();
    return l.client.POST(RADICE, {
      // il nome va in un'intestazione: nell'indirizzo finirebbe nei registri
      params: { path: dove(l), query: { client_file_id: id }, header: { "X-HCM-File-Name": encodeURIComponent(nome) } },
      body: byte as unknown as string,
      bodySerializer: (b: unknown) => b as BodyInit,
      headers: { "Content-Type": tipoDi(nome) ?? "application/octet-stream" },
    });
  });

export const controllaFile = (l: Luogo, id: string, segnale?: AbortSignal) =>
  prova<Caricato>(() => l.client.POST(`${RADICE}/{client_file_id}/check`, { params: { path: { ...dove(l), client_file_id: id } }, ...(segnale ? { signal: segnale } : {}) }));

export const scaricaFile = (l: Luogo, id: string, segnale?: AbortSignal) =>
  prova<Blob>(() => l.client.GET(`${RADICE}/{file_id}/content`, { params: { path: { ...dove(l), file_id: id } }, parseAs: "blob", ...(segnale ? { signal: segnale } : {}) }) as Promise<{ data?: unknown; error?: unknown; response: Response }>);

// --- Testi -------------------------------------------------------------------------------------------------------------

export function dimensione(byte: number): string {
  if (byte < 1024 * 1024) return `${Math.max(1, Math.round(byte / 1024))} KB`;
  return `${(byte / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;
}
export const quantiAllegati = (n: number) => (n === 1 ? "1 allegato" : `${n} allegati`);
/** L'anteprima di un messaggio che può avere solo allegati. */
export const anteprima = (m: { preview: string; attachment_count: number }) =>
  m.attachment_count === 0 ? m.preview : m.preview ? `${m.preview} (${quantiAllegati(m.attachment_count)})` : quantiAllegati(m.attachment_count);

const RIFIUTI: Record<string, string> = {
  file_tipo_non_ammesso: "Errore: il contenuto non è una foto JPG o PNG, un PDF, un Word .docx o un Excel .xlsx.",
  file_vuoto: "Errore: il file è vuoto.",
  file_troppo_grande: "Errore: il file è troppo grande. Il limite è 10 MB.",
  file_danneggiato: "Errore: il file è danneggiato o protetto da password. Aprilo, salvalo di nuovo e riprova.",
  file_con_macro: "Errore: il file contiene macro, che per sicurezza non si accettano. Salvalo senza macro.",
  file_nome_non_valido: "Errore: il nome del file non è valido. Rinominalo e riprova.",
};
export const TESTO_RIFIUTATO = "Errore: il controllo antivirus ha trovato un problema. Questo file non si può mandare.";
/** Perché non si può prendere, prima ancora di mandarlo. */
export const nonAmmesso = (f: { name: string; size: number }): string | undefined =>
  !tipoDi(f.name) ? RIFIUTI["file_tipo_non_ammesso"] : f.size === 0 ? RIFIUTI["file_vuoto"] : f.size > MAX_BYTE ? RIFIUTI["file_troppo_grande"] : undefined;

export function testoErroreFile(p: Problema, azione: string): string {
  const c = p.campi.find((x) => x.campo === "file")?.codice ?? "";
  if (RIFIUTI[c]) return RIFIUTI[c];
  if (p.code === "troppi_file_in_attesa") return "Errore: hai già troppi file caricati e non inviati. Invia quelli pronti o riprova domani.";
  if (p.stato === 403) return "Errore: il tuo accesso non consente gli allegati.";
  if (p.stato === 404) return "Errore: il file non è più disponibile per te.";
  if (p.stato === 503) return `Errore: il servizio degli allegati non è disponibile. ${azione} non è riuscito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}
/** Gli errori di un invio che dipendono dai suoi allegati. */
export function testoAllegatiRespinti(p: Problema): string | undefined {
  if (p.code === "allegato_non_pronto") return "Errore: un allegato non è più pronto. Guarda qui sotto quale, poi invia di nuovo.";
  if (p.code === "allegato_gia_usato") return "Errore: un allegato è già in un altro messaggio. Toglilo e aggiungilo di nuovo.";
  if (p.campi.some((c) => c.codice === "allegato_rifiutato")) return "Errore: un allegato non si può mandare. Toglilo e invia di nuovo.";
  return undefined;
}
