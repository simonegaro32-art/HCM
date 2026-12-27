/**
 * Foto e file nei messaggi e negli annunci (W-CHT-003, W-CHT-010; CA-CHT-003-01; DEC-181…184). Logica pura: archivio e rete iniettati.
 *
 * - In uscita: il file scelto si salva cifrato con il suo messaggio e parte prima di lui, appena c'è rete. Il messaggio parte quando
 *   la sede ha ricevuto e controllato tutti i suoi file; intanto gli altri invii non aspettano.
 * - In arrivo: un file resta sul telefono finché ci resta il messaggio o l'annuncio che lo contiene.
 * - La sede fa i controlli veri. Qui si dice subito ciò che non passerebbe, senza aspettare la rete.
 */
import { testoRespinta } from "../agenda/agenda-pura";
import { oggiIn, ora } from "../agenda/date-pura";
import { chiama, type Fetch } from "../rete-pura";
import type { Ambito } from "../sync/coda";

export const FILE_MASSIMI = 5;
const MEGA = 1024 * 1024;
export const BYTE_MASSIMI = 10 * MEGA;
/** Quanto possono occupare sul telefono i file ricevuti (VALORE PROVVISORIO). */
export const SPAZIO_RICEVUTI = 50 * MEGA;

const JPEG = "image/jpeg";
const PNG = "image/png";
const ESTENSIONI: Record<string, string> = {
  jpg: JPEG, jpeg: JPEG, png: PNG, pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
};
/** Solo questi: per gli altri il telefono non li propone nemmeno. */
export const TIPI_DOCUMENTO = Object.values(ESTENSIONI).filter((t, i, tutti) => tutti.indexOf(t) === i);
export const eFoto = (tipo: string): boolean => tipo === JPEG || tipo === PNG;

/** Un file dentro un messaggio o un annuncio, come lo dà la sede. `client_file_id` solo nei propri messaggi. */
export interface Allegato { id: string; name: string; media_type: string; size_bytes: number; client_file_id: string | null }
/** Un file appena scelto, ancora solo in memoria. */
export interface FileScelto { readonly nome: string; readonly tipo: string; readonly dati: Uint8Array }

/**
 * `nuovo`: mai mandato. `mandato`: provato, la sede dirà se le è arrivato. `in_verifica`: la sede l'ha e lo sta controllando.
 * `pronto`: il messaggio può partire. `rifiutato`: non passerà mai, e `codice` dice perché.
 */
export type StatoFile = "nuovo" | "mandato" | "in_verifica" | "pronto" | "rifiutato";
export interface FileInUscita { readonly id: string; readonly nome: string; readonly tipo: string; readonly byte: number; readonly stato: StatoFile; readonly codice: string | null }
export interface FileRicevuto { readonly id: string; readonly byte: number; /** Millisecondi epoch. */ readonly arrivato: number }

export interface ArchivioFile {
  /** Senza i contenuti, nell'ordine in cui sono stati aggiunti. */
  inUscita(a: Ambito): Promise<FileInUscita[]>;
  aggiungi(a: Ambito, f: FileInUscita, dati: Uint8Array): Promise<void>;
  contenutoInUscita(a: Ambito, id: string): Promise<Uint8Array | null>;
  segna(a: Ambito, id: string, stato: StatoFile, codice: string | null): Promise<void>;
  togliInUscita(a: Ambito, id: string): Promise<void>;
  ricevuti(a: Ambito): Promise<FileRicevuto[]>;
  ricevi(a: Ambito, f: FileRicevuto, dati: Uint8Array): Promise<void>;
  contenutoRicevuto(a: Ambito, id: string): Promise<Uint8Array | null>;
  togliRicevuto(a: Ambito, id: string): Promise<void>;
  /** Toglie i ricevuti degli altri account. */
  tieniSolo(a: Ambito): Promise<void>;
  /** Uscita dall'account: via ciò che si è letto dalla sede. Ciò che deve ancora partire resta con la sua registrazione. */
  cancellaRicevuti(): Promise<void>;
  /** Cancellazione chiesta dalla sede: via anche ciò che non è partito. */
  cancellaTutto(): Promise<void>;
}

// --- Scegliere ---------------------------------------------------------------------------------------------------------

/** Il tipo secondo il telefono, o secondo il nome quando il telefono non lo sa. */
export function tipoDi(nome: string, dichiarato: string | null | undefined): string | null {
  if (dichiarato && TIPI_DOCUMENTO.includes(dichiarato)) return dichiarato;
  return ESTENSIONI[/\.([a-z0-9]+)$/i.exec(nome)?.[1]?.toLowerCase() ?? ""] ?? null;
}
/** Le foto prese dalla raccolta escono in JPEG anche se il telefono le dichiara ancora HEIC o WebP: valgono i primi byte. */
export function tipoVero(nome: string, dichiarato: string | null | undefined, dati: Uint8Array): string | null {
  if (dati[0] === 0xff && dati[1] === 0xd8 && dati[2] === 0xff) return JPEG;
  if (dati[0] === 0x89 && dati[1] === 0x50 && dati[2] === 0x4e && dati[3] === 0x47) return PNG;
  return tipoDi(nome, dichiarato);
}
const estensione = (tipo: string): string => Object.entries(ESTENSIONI).find(([, t]) => t === tipo)?.[0] ?? "";
/** Il nome di una foto fatta adesso: quello del telefono non dice niente. */
export const nomeFoto = (adesso: number, fuso: string, tipo: string): string => nomeNuovo("Foto", adesso, fuso, tipo);
const nomeNuovo = (cosa: string, adesso: number, fuso: string, tipo: string): string => `${cosa} ${oggiIn(fuso, adesso)} ${ora(adesso, fuso).replace(":", ".")}.${estensione(tipo)}`;
/**
 * Il nome con cui parte. `IMG_1.heic` diventata JPEG si chiama `IMG_1.jpg`; un documento che il telefono indica solo con un numero prende
 * il giorno e l'ora.
 */
export function nomePer(nome: string, tipo: string, adesso: number, fuso: string): string {
  if (tipoDi(nome, null) === tipo) return nome;
  const senza = eFoto(tipo) ? /^(.+)\.[a-z0-9]{1,5}$/i.exec(nome)?.[1] : undefined;
  return senza !== undefined ? `${senza}.${estensione(tipo)}` : nomeNuovo(eFoto(tipo) ? "Foto" : "Documento", adesso, fuso, tipo);
}

export const testoRifiuto = (codice: string): string => TESTI[codice] ?? TESTI["file_non_valido"]!;
const TESTI: Record<string, string> = {
  file_tipo_non_ammesso: "Si possono mandare solo foto, PDF, documenti Word (.docx) e fogli Excel (.xlsx).",
  file_vuoto: "Un file è vuoto.",
  file_troppo_grande: "Un file è troppo grande: al massimo 10 MB.",
  file_danneggiato: "Un file è danneggiato o protetto e non si può aprire.",
  file_con_macro: "Un file contiene dei programmi (macro): salvalo senza e riprova.",
  file_nome_non_valido: "Un file ha un nome che non va bene: cambialo e riprova.",
  file_non_valido: "La sede non ha accettato un file.",
  file_mancante: "Un file non è più sul telefono: allegalo di nuovo.",
  allegato_rifiutato: "Il controllo antivirus della sede ha bloccato un file.",
  allegato_gia_arrivato: "Un file era già in un altro messaggio: allegalo di nuovo.",
  evento_duplicato: "Un file non corrisponde a quello che ha la sede: allegalo di nuovo.",
};
/** Perché una registrazione non è stata accettata, che sia per un suo file o per altro. */
export const spiega = (codice: string): string => TESTI[codice] ?? testoRespinta(codice);

/** `null`: si può allegare. Altrimenti il codice del motivo. */
export function nonAmmesso(tipo: string | null, byte: number): string | null {
  if (tipo === null) return "file_tipo_non_ammesso";
  if (byte < 1) return "file_vuoto";
  return byte > BYTE_MASSIMI ? "file_troppo_grande" : null;
}

// --- Rete --------------------------------------------------------------------------------------------------------------

const CLIENT = { "X-HCM-Client": "android" };
const oggetto = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const RADICE = "/api/v1/me/files";
/** `rete` e `attesa`: si riprova più tardi. `assente`: la sede non ce l'ha. */
export type EsitoFile = { tipo: "stato"; stato: "pronto" | "in_verifica" } | { tipo: "rifiutato"; codice: string } | { tipo: "assente" } | { tipo: "rete" } | { tipo: "attesa"; http: number; codice?: unknown };
/** Perché i file non partono anche se c'è rete. */
export type ProblemaFile = "sede" | "troppi" | "lento" | "telefono";
export const TESTO_PROBLEMA: Record<ProblemaFile, string> = {
  sede: "la sede ha un problema tecnico. È al sicuro sul telefono e riparte da solo.",
  troppi: "hai già troppi file mandati a metà. Riparte da solo, al più tardi domani.",
  lento: "la rete è troppo lenta per il file. Riprova da solo fra qualche minuto.",
  telefono: "il telefono non riesce a leggere il file. Riprova da solo.",
};

function esito(x: { r: Response; corpo: unknown } | null): EsitoFile {
  if (x === null) return { tipo: "rete" };
  const { status } = x.r;
  const c = (oggetto(x.corpo) ? x.corpo : {}) as { state?: unknown; code?: unknown; field_errors?: { code?: unknown }[] };
  if (x.r.ok) {
    if (c.state === "pronto" || c.state === "in_verifica") return { tipo: "stato", stato: c.state };
    return c.state === "rifiutato" ? { tipo: "rifiutato", codice: "allegato_rifiutato" } : { tipo: "attesa", http: status };
  }
  if (status === 404) return { tipo: "assente" };
  if (status === 422) return { tipo: "rifiutato", codice: String(c.field_errors?.[0]?.code ?? "file_non_valido") };
  if (status === 409 && c.code === "evento_duplicato") return { tipo: "rifiutato", codice: "evento_duplicato" };
  if (status === 403 && c.code === "non_consentito") return { tipo: "rifiutato", codice: "permesso_negato" };
  return { tipo: "attesa", http: status, codice: c.code };
}
export const chiediFile = async (fetch: Fetch, base: string, id: string): Promise<EsitoFile> => esito(await chiama(fetch, `${base}${RADICE}/${encodeURIComponent(id)}/check`, { method: "POST", headers: CLIENT }));
/** Il nome va in un'intestazione, non nell'indirizzo: gli indirizzi finiscono nei registri. */
export const mandaFile = async (fetch: Fetch, base: string, f: Pick<FileInUscita, "id" | "nome" | "tipo">, dati: Uint8Array): Promise<EsitoFile> =>
  esito(await chiama(fetch, `${base}${RADICE}?client_file_id=${encodeURIComponent(f.id)}`, { method: "POST", headers: { ...CLIENT, "content-type": f.tipo, "X-HCM-File-Name": encodeURIComponent(f.nome) }, body: dati as unknown as BodyInit }));

export type FileLetto = { tipo: "ok"; dati: Uint8Array } | { tipo: "rete" | "tolto" | "errore" };
export async function scaricaFile(fetch: Fetch, base: string, f: Pick<Allegato, "id" | "size_bytes">): Promise<FileLetto> {
  const x = await chiama(fetch, `${base}${RADICE}/${encodeURIComponent(f.id)}/content`, { headers: CLIENT }, async (r) => (r.ok ? new Uint8Array(await r.arrayBuffer()) : null));
  if (x === null) return { tipo: "rete" };
  if (x.r.status === 404 || x.r.status === 403) return { tipo: "tolto" };
  return x.corpo !== null && x.corpo.length === f.size_bytes ? { tipo: "ok", dati: x.corpo } : { tipo: "errore" }; // uno a metà non si conserva
}

// --- Testi -------------------------------------------------------------------------------------------------------------

export function peso(byte: number): string {
  if (byte < 1024) return "meno di 1 KB";
  return byte < MEGA ? `${Math.round(byte / 1024)} KB` : `${(byte / MEGA).toFixed(1).replace(".", ",")} MB`;
}
export const genere = (tipo: string): string => (eFoto(tipo) ? "Foto" : tipo === "application/pdf" ? "PDF" : tipo.includes("wordprocessing") ? "Documento Word" : tipo.includes("spreadsheet") ? "Foglio Excel" : "File");
export const quantiAllegati = (n: number): string => (n === 1 ? "1 allegato" : `${n} allegati`);
export const statoInUscita = (f: Pick<FileInUscita, "stato" | "codice">, inInvio: boolean): string => {
  if (f.stato === "rifiutato") return testoRifiuto(f.codice ?? "");
  if (f.stato === "pronto") return "Arrivato alla sede";
  if (f.stato === "in_verifica") return "Arrivato: la sede lo sta controllando";
  return inInvio ? "Invio in corso" : "Da inviare";
};

/** Assente nelle copie salvate da una versione di prima. */
export const validaAllegati = (v: unknown): boolean =>
  v === undefined || (Array.isArray(v) && v.every((x) => oggetto(x) && ["id", "name", "media_type"].every((k) => typeof x[k] === "string") && Number.isInteger(x["size_bytes"]) && (x["client_file_id"] === null || typeof x["client_file_id"] === "string")));

// --- Archivio in memoria, per le prove ---------------------------------------------------------------------------------

export class ArchivioFileMemoria implements ArchivioFile {
  readonly uscita = new Map<string, { a: string; f: FileInUscita; dati: Uint8Array }>();
  readonly arrivo = new Map<string, { a: string; f: FileRicevuto; dati: Uint8Array }>();
  private readonly di = (a: Ambito) => JSON.stringify([a.tenantId, a.accountId]);
  private readonly k = (a: Ambito, id: string) => `${this.di(a)} ${id}`;
  async inUscita(a: Ambito) {
    return [...this.uscita.values()].filter((x) => x.a === this.di(a)).map((x) => x.f);
  }
  async aggiungi(a: Ambito, f: FileInUscita, dati: Uint8Array) {
    this.uscita.set(this.k(a, f.id), { a: this.di(a), f, dati });
  }
  async contenutoInUscita(a: Ambito, id: string) {
    return this.uscita.get(this.k(a, id))?.dati ?? null;
  }
  async segna(a: Ambito, id: string, stato: StatoFile, codice: string | null) {
    const x = this.uscita.get(this.k(a, id));
    if (x !== undefined) this.uscita.set(this.k(a, id), { ...x, f: { ...x.f, stato, codice } });
  }
  async togliInUscita(a: Ambito, id: string) {
    this.uscita.delete(this.k(a, id));
  }
  async ricevuti(a: Ambito) {
    return [...this.arrivo.values()].filter((x) => x.a === this.di(a)).map((x) => x.f);
  }
  async ricevi(a: Ambito, f: FileRicevuto, dati: Uint8Array) {
    this.arrivo.set(this.k(a, f.id), { a: this.di(a), f, dati });
  }
  async contenutoRicevuto(a: Ambito, id: string) {
    return this.arrivo.get(this.k(a, id))?.dati ?? null;
  }
  async togliRicevuto(a: Ambito, id: string) {
    this.arrivo.delete(this.k(a, id));
  }
  async tieniSolo(a: Ambito) {
    for (const [k, x] of this.arrivo) if (x.a !== this.di(a)) this.arrivo.delete(k);
  }
  async cancellaRicevuti() {
    this.arrivo.clear();
  }
  async cancellaTutto() {
    this.arrivo.clear();
    this.uscita.clear();
  }
}
