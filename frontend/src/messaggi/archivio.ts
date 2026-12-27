// Archivio e ricerca di messaggi e annunci (W-CHT-020, W-CHT-007; DEC-185…187). Che cosa si può trovare lo decide il server: le
// conversazioni individuali dei colleghi non escono e non si contano. Le parole cercate non restano nelle bozze né nell'indirizzo.
import type { components, operations } from "@hcm/api-types";
import type { Luogo } from "../hub/api";
import { prova, type Problema } from "../operatori/api";
import { quantiAllegati } from "./file";

type S = components["schemas"];
export type Trovato = S["CerVoce"];
export type PaginaArchivio = S["CerPagina"];
type Domanda = NonNullable<operations["messaggi_cerca"]["parameters"]["query"]>;

/** Come stanno nel modulo: stringhe vuote dove non si è scelto nulla. */
export interface Filtri { q: string; kind: string; operator: string; from: string; to: string; attachment: string; urgent: string }
export const SENZA_FILTRI: Filtri = { q: "", kind: "", operator: "", from: "", to: "", attachment: "", urgent: "" };
export const PAROLE_MASSIME = 80; // caratteri

export const DOVE = [
  { valore: "sede", testo: "Canale della sede" },
  { valore: "individuale", testo: "Le mie conversazioni a due" },
  { valore: "annuncio", testo: "Annunci" },
];
export const ALLEGATI = [
  { valore: "qualsiasi", testo: "Con un allegato" },
  { valore: "foto", testo: "Con una foto" },
  { valore: "pdf", testo: "Con un PDF" },
  { valore: "word", testo: "Con un documento Word" },
  { valore: "excel", testo: "Con un foglio Excel" },
];
export const URGENTI = [
  { valore: "qualsiasi", testo: "Solo urgenti" },
  { valore: "in_attesa", testo: "Urgenti in attesa" },
  { valore: "in_carico", testo: "Urgenti in carico" },
  { valore: "risolta", testo: "Urgenti risolti" },
];

export const cercaArchivio = (l: Luogo, f: Filtri, cursore?: string, segnale?: AbortSignal) =>
  prova<PaginaArchivio>(() => {
    const scelti = Object.fromEntries(Object.entries({ ...f, q: f.q.trim(), cursor: cursore ?? "" }).filter(([, v]) => v)) as Domanda;
    return l.client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/search", { params: { path: { tenant_id: l.tenantId, site_id: l.siteId }, query: scelti }, ...(segnale ? { signal: segnale } : {}) });
  });

/** Aggiunge la pagina dopo: se intanto è arrivato qualcosa non ci sono doppioni. */
export const accoda = (prima: PaginaArchivio, dopo: PaginaArchivio): PaginaArchivio => {
  const visti = new Set(prima.items.map((x) => x.id));
  return { ...dopo, as_of: prima.as_of, items: [...prima.items, ...dopo.items.filter((x) => !visti.has(x.id))] };
};

/** Che cosa la ricerca non ha potuto guardare: si dice sempre. */
export function nonGuardati(p: PaginaArchivio, cercato: boolean): string[] {
  if (!cercato) return [];
  if (!p.searches_files) return ["Con il tuo accesso la ricerca guarda i testi e i nomi dei file, non quello che c'è scritto dentro."];
  const uno = (n: number, x: string, y: string) => (n === 1 ? x : y);
  return [
    p.pending_files ? `Attenzione: ${quantiAllegati(p.pending_files)} ${uno(p.pending_files, "non è ancora stato letto e per ora si trova", "non sono ancora stati letti e per ora si trovano")} solo dal nome. Riprova più tardi.` : "",
    p.partial_files ? `${quantiAllegati(p.partial_files)} ${uno(p.partial_files, "è stato letto", "sono stati letti")} solo in parte, perché molto ${uno(p.partial_files, "lungo o rovinato", "lunghi o rovinati")}: una parola potrebbe essere nel resto.` : "",
    p.unreadable_files ? `${quantiAllegati(p.unreadable_files)} ${uno(p.unreadable_files, "non si riesce a leggere e si trova", "non si riescono a leggere e si trovano")} solo dal nome: per esempio perché ${uno(p.unreadable_files, "è protetto", "sono protetti")} da password.` : "",
  ].filter(Boolean);
}

export function testoErroreArchivio(p: Problema, azione: string): string {
  const codici = p.campi.map((c) => c.codice);
  if (p.stato === 403) return "Errore: il tuo accesso non consente di cercare nell'archivio. Se ti serve, chiedilo alla Direzione.";
  if (codici.includes("ricerca_senza_parole")) return "Errore: scrivi da una a otto parole, con lettere o numeri.";
  if (codici.includes("periodo_non_valido")) return "Errore: il periodo non è valido. Il primo giorno deve venire prima dell'ultimo.";
  if (p.code === "contesto_sede_diverso") return "Errore: la sede di lavoro è cambiata in un'altra finestra.";
  if (p.stato === 422) return "Errore: la ricerca non è valida. Controlla le parole e i filtri.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è riuscita: riprova tra poco.`;
  return `Errore: ${azione} non è riuscita. Riprova.`;
}
