/**
 * Titolo offline locale (W-OFF-003 parte 2, REQ-OFF-003, CA-OFF-003-01). Logica pura, senza rete né archivio.
 *
 * Il server è l'unico che emette titoli e ne decide scadenza e revoca. Il client:
 * - non estende MAI una scadenza (per lo stesso titolo tiene la più vicina);
 * - stima l'ora del server come `server_time` ricevuto + tempo trascorso da allora;
 * - fail closed (Q4): se l'orologio del telefono è indietro di oltre 2 minuti rispetto all'ultimo `server_time`
 *   ricevuto, o rispetto all'ora locale della ricezione, il titolo vale "scaduto";
 * - un titolo scaduto o revocato si sostituisce solo con titoli NUOVI (id mai visti) ricevuti dal server:
 *   la riconnessione, da sola, non lo riattiva.
 * Il blocco delle funzioni offline e la visita in corso (DEC-29) sono di W-OFF-001.
 */

export const TOLLERANZA_OROLOGIO_MS = 2 * 60 * 1000;
const MAX_SCARTATI = 100;

export type StatoTitolo = "valido" | "scaduto" | "revocato" | "assente" | "non_disponibile";

export interface GrantLocale {
  readonly id: string;
  readonly siteId: string;
  readonly expiresAt: number; // ms epoch (ora del server)
}

export interface TitoloLocale {
  readonly versione: 1;
  readonly grants: readonly GrantLocale[];
  /** Minimo delle scadenze dei grant (ms epoch, ora del server). */
  readonly expiresAt: number;
  readonly serverTime: number;
  /** Ora locale (ms) e tempo monotono (ms) alla ricezione. */
  readonly ricevutoSistema: number;
  readonly ricevutoMonotono: number;
  readonly revocato: boolean;
  /** Id di titoli già scaduti o revocati: non si riattivano mai, nemmeno se il server li ripresenta. */
  readonly scartati: readonly string[];
}

export interface Istanti {
  readonly sistema: number;
  readonly monotono: number;
}

export interface VistaTitolo {
  readonly stato: StatoTitolo;
  /** Scadenza stimata sull'ora locale (ms epoch) solo per "valido". */
  readonly scadeIlLocale: number | null;
}

/** Tempo passato fra due istanti, mai negativo: il più lungo fra i due orologi (quello monotono può fermarsi col telefono in riposo). */
export function passato(da: Istanti, a: Istanti): number {
  return Math.max(0, a.sistema - da.sistema, a.monotono - da.monotono);
}

/**
 * I due orologi non sono d'accordo su quanto tempo è passato: qualcuno ha corretto l'ora, o il telefono ha riposato. L'ora del
 * server stimata può essere sbagliata: con la rete si richiede. Falso se i due tempi non si possono confrontare (app riavviata).
 */
export function orologiDiscordi(t: TitoloLocale, ora: Istanti): boolean {
  const monotono = ora.monotono - t.ricevutoMonotono;
  return monotono >= 0 && Math.abs(ora.sistema - t.ricevutoSistema - monotono) > TOLLERANZA_OROLOGIO_MS;
}

/** Tempo trascorso dalla ricezione; dentro lo stesso avvio conta anche il tempo monotono. */
function trascorso(t: TitoloLocale, ora: Istanti): number {
  return passato({ sistema: t.ricevutoSistema, monotono: t.ricevutoMonotono }, ora);
}

export function oraStimata(t: TitoloLocale, ora: Istanti): number {
  return t.serverTime + trascorso(t, ora);
}

/** Orologio del telefono indietro oltre la tolleranza rispetto al server o alla ricezione (fail closed). */
export function orologioIndietro(t: TitoloLocale, ora: Istanti): boolean {
  return ora.sistema < t.serverTime - TOLLERANZA_OROLOGIO_MS || ora.sistema < t.ricevutoSistema - TOLLERANZA_OROLOGIO_MS;
}

export function valutaTitolo(t: TitoloLocale | null, ora: Istanti): VistaTitolo {
  if (t === null) return { stato: "assente", scadeIlLocale: null };
  if (t.revocato) return { stato: "revocato", scadeIlLocale: null };
  const indietro = orologioIndietro(t, ora);
  if (indietro || oraStimata(t, ora) >= t.expiresAt) return { stato: "scaduto", scadeIlLocale: null };
  return { stato: "valido", scadeIlLocale: ora.sistema + (t.expiresAt - oraStimata(t, ora)) };
}

export type StatoPresentato = "valido" | "scaduto" | "revocato" | "assente";

export interface RispostaHandshake {
  readonly serverTime: number;
  readonly presentedGrantStatus: StatoPresentato;
  readonly deviceRevoked: boolean;
  /** `richiesto`: il server chiede la cancellazione dei dati del telefono (DEC-43). Altro valore o assente: `null`. */
  readonly wipe: "richiesto" | null;
  readonly grants: readonly GrantLocale[];
  /** Il server è stato ripristinato (DEC-222): le registrazioni confermate fra i due istanti (ora sua) si rimandano. */
  readonly ripristino: { readonly da: number; readonly a: number } | null;
}

/** Il server conferma un poco dopo aver ricevuto: ciò che ha ricevuto appena prima del punto può averlo scritto dopo. */
export const MARGINE_RIPRISTINO_MS = 5 * 60_000;

/** Legge la risposta del server; `null` se la forma non è quella del contratto (nessun cambiamento locale). */
export function leggiRisposta(corpo: unknown): RispostaHandshake | null {
  if (typeof corpo !== "object" || corpo === null) return null;
  const c = corpo as Record<string, unknown>;
  const ms = (v: unknown): number | null => {
    if (typeof v !== "string") return null;
    const n = Date.parse(v);
    return Number.isFinite(n) ? n : null;
  };
  const serverTime = ms(c["server_time"]);
  const stato = c["presented_grant_status"];
  if (serverTime === null || typeof c["device_revoked"] !== "boolean") return null;
  if (stato !== "valido" && stato !== "scaduto" && stato !== "revocato" && stato !== "assente") return null;
  if (!Array.isArray(c["grants"])) return null;
  const grants: GrantLocale[] = [];
  for (const g of c["grants"] as unknown[]) {
    const r = (g ?? {}) as Record<string, unknown>;
    const exp = ms(r["expires_at"]);
    if (typeof r["id"] !== "string" || typeof r["site_id"] !== "string" || exp === null) return null;
    grants.push({ id: r["id"], siteId: r["site_id"], expiresAt: exp });
  }
  // Illeggibile = risposta non valida: ignorarlo perderebbe in silenzio le registrazioni.
  const r = c["restore"] as Record<string, unknown> | null | undefined;
  const da = ms(r?.["recovered_to"]);
  const a = ms(r?.["reopened_at"]);
  if (r !== null && r !== undefined && (da === null || a === null)) return null;
  const ripristino = da === null || a === null ? null : { da: da - MARGINE_RIPRISTINO_MS, a };
  return { ripristino, serverTime, presentedGrantStatus: stato, deviceRevoked: c["device_revoked"], wipe: c["wipe"] === "richiesto" ? "richiesto" : null, grants };
}

function unisci(a: readonly string[], b: readonly string[]): string[] {
  return [...new Set([...a, ...b])].slice(-MAX_SCARTATI);
}

/**
 * Grant da presentare al server: il più recente ricevuto (quello dell'ultima risposta, scadenza più lontana),
 * mai uno già scaduto in locale né uno scartato.
 */
export function grantDaPresentare(t: TitoloLocale | null, ora: Istanti): string | null {
  if (t === null || t.revocato) return null;
  const adesso = oraStimata(t, ora);
  const vivi = t.grants.filter((g) => g.expiresAt > adesso && !t.scartati.includes(g.id));
  if (vivi.length === 0) return null;
  // Ordine totale (scadenza più lontana, poi id): lo stesso insieme dà sempre lo stesso grant.
  return [...vivi].sort((x, y) => y.expiresAt - x.expiresAt || (x.id < y.id ? -1 : x.id > y.id ? 1 : 0))[0]!.id;
}

/**
 * Il server non riconosce il grant presentato (404/422): non si ripresenta più. Se non restano grant il titolo
 * vale "scaduto" (mai revocato: nessuna decisione del server); la scadenza non si sposta mai in avanti.
 */
export function scartaGrant(t: TitoloLocale | null, id: string): TitoloLocale | null {
  if (t === null || t.revocato) return t;
  const grants = t.grants.filter((g) => g.id !== id);
  return {
    ...t,
    grants,
    expiresAt: grants.length === 0 ? 0 : t.expiresAt,
    scartati: unisci(t.scartati, [id]),
  };
}

/** Titolo locale marcato revocato (logout, 401, sblocco fallito, revoca del server). I grant diventano "scartati". */
export function revoca(t: TitoloLocale | null): TitoloLocale | null {
  if (t === null) return null;
  return { ...t, revocato: true, grants: [], scartati: unisci(t.scartati, t.grants.map((g) => g.id)) };
}

/**
 * Nuovo titolo locale dopo un handshake riuscito. Regole:
 * - revoca del server (titolo presentato `revocato`/`assente`, o dispositivo revocato) -> revocato, nessun grant nuovo;
 * - titolo presentato `scaduto` -> la scadenza locale si abbassa all'ora del server (mai si alza);
 * - grants non vuoti (id non scartati, ancora vivi): l'insieme diventa ESATTAMENTE quello del server (a ogni handshake
 *   il server emette id nuovi e sostituisce i precedenti: quelli vecchi, anche di sedi tolte, vanno in `scartati`);
 *   serverTime e istanti di ricezione si aggiornano insieme; un grant con lo stesso id di uno noto tiene la scadenza
 *   più vicina; con titolo locale scaduto o revocato i grant già noti restano morti;
 * - nessun grant utilizzabile: il titolo locale resta com'è (scadenza, serverTime e istanti invariati insieme).
 */
export function applicaHandshake(
  attuale: TitoloLocale | null,
  r: RispostaHandshake,
  ora: Istanti,
  presentato: boolean,
): TitoloLocale | null {
  const base = attuale ?? { versione: 1 as const, grants: [], expiresAt: 0, serverTime: 0, ricevutoSistema: 0, ricevutoMonotono: 0, revocato: false, scartati: [] };
  if (r.deviceRevoked || r.presentedGrantStatus === "revocato" || (presentato && r.presentedGrantStatus === "assente")) {
    const rv = revoca(attuale);
    return rv ?? { ...base, revocato: true, serverTime: r.serverTime, ricevutoSistema: ora.sistema, ricevutoMonotono: ora.monotono };
  }
  let corrente = attuale;
  if (corrente !== null && r.presentedGrantStatus === "scaduto") {
    corrente = { ...corrente, expiresAt: Math.min(corrente.expiresAt, r.serverTime) };
  }
  const vivo = valutaTitolo(corrente, ora).stato === "valido";
  const precedenti = corrente?.grants ?? [];
  const morti = new Set(corrente?.scartati ?? []);
  if (!vivo) for (const g of precedenti) morti.add(g.id);
  const noti = new Map(precedenti.map((g) => [g.id, g]));
  const nuovi: GrantLocale[] = [];
  for (const g of r.grants) {
    if (g.expiresAt <= r.serverTime || morti.has(g.id)) continue;
    const gia = noti.get(g.id);
    nuovi.push(gia === undefined ? g : { ...gia, expiresAt: Math.min(gia.expiresAt, g.expiresAt) });
  }
  if (nuovi.length === 0) {
    if (corrente === null) return null;
    return { ...corrente, scartati: unisci(corrente.scartati, [...morti]) };
  }
  const tenuti = new Set(nuovi.map((g) => g.id));
  const sostituiti = precedenti.map((g) => g.id).filter((id) => !tenuti.has(id));
  return {
    versione: 1,
    grants: nuovi,
    expiresAt: Math.min(...nuovi.map((g) => g.expiresAt)),
    serverTime: r.serverTime,
    ricevutoSistema: ora.sistema,
    ricevutoMonotono: ora.monotono,
    revocato: false,
    scartati: unisci(unisci(corrente?.scartati ?? [], [...morti]), sostituiti),
  };
}

/** Lettura difensiva dall'archivio: ciò che non è valido vale "assente" (fail closed). */
export function leggiSalvato(grezzo: string | null): TitoloLocale | null {
  if (grezzo === null) return null;
  try {
    const v = JSON.parse(grezzo) as Partial<TitoloLocale>;
    const num = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
    if (
      v.versione !== 1 ||
      !Array.isArray(v.grants) ||
      !Array.isArray(v.scartati) ||
      typeof v.revocato !== "boolean" ||
      !num(v.expiresAt) ||
      !num(v.serverTime) ||
      !num(v.ricevutoSistema) ||
      !num(v.ricevutoMonotono)
    )
      return null;
    const grants = v.grants.filter(
      (g): g is GrantLocale => typeof g?.id === "string" && typeof g.siteId === "string" && num(g.expiresAt),
    );
    if (grants.length !== v.grants.length) return null;
    return {
      versione: 1,
      grants,
      expiresAt: v.expiresAt,
      serverTime: v.serverTime,
      ricevutoSistema: v.ricevutoSistema,
      ricevutoMonotono: v.ricevutoMonotono,
      revocato: v.revocato,
      scartati: v.scartati.filter((s): s is string => typeof s === "string"),
    };
  } catch {
    return null;
  }
}

/** Testo per la Home (UI-PR: stato sempre in parole). */
export function testoTitolo(v: VistaTitolo): string {
  switch (v.stato) {
    case "valido": {
      const d = new Date(v.scadeIlLocale ?? 0);
      const hh = String(d.getHours()).padStart(2, "0");
      const mm = String(d.getMinutes()).padStart(2, "0");
      return `Lavoro offline consentito fino alle ${hh}:${mm}`;
    }
    case "scaduto":
      return "Lavoro offline scaduto: collegati a internet";
    case "revocato":
      return "Lavoro offline revocato";
    case "non_disponibile":
      return "Lavoro offline non disponibile per questo accesso";
    default:
      return "Lavoro offline non ancora disponibile: collegati a internet";
  }
}
