/**
 * Agenda dell'operatore e scheda della visita (W-HUB-031, W-APP-001/002/003, W-OPS-005/006, W-HUB-023, DEC-145…147). Logica pura,
 * senza moduli nativi: lettura di `GET /me/agenda` e `GET /me/visits/{id}`, registrazione con `POST /me/visits/{id}/events`.
 *
 * - Sola lettura per la pianificazione: da qui nessun orario cambia.
 * - Che cosa si può registrare adesso lo dice il server (`actions`): l'app non lo indovina.
 * - Un invio porta un `client_event_id`: ripetere lo STESSO tocco dopo un errore di rete non registra due volte.
 * - In questa ondata serve la rete: senza risposta l'app dice che non sa se la registrazione è arrivata. La copia sul telefono e la
 *   coda arrivano con l'ondata 2 (W-OPS-007, W-APP-010).
 * - Nessun conteggio del lavoro svolto (REQ-APP-012).
 */
import { giorniDa, lunedi, ora, piuGiorni, piuMesi, primoDelMese } from "./date-pura";

export type StatoEsecuzione = "non_applicabile" | "da_eseguire" | "arrivata" | "in_corso" | "completata" | "interrotta" | "non_eseguita";
export type Azione = "arrivo" | "inizio" | "fine" | "interruzione" | "non_eseguita";
export type Motivo =
  | "paziente_assente" | "contatto_non_riuscito" | "paziente_rifiuta" | "accesso_impossibile" | "attrezzatura_mancante"
  | "paziente" | "attrezzatura" | "operatore" | "ambiente" | "altro";

export interface Esecuzione {
  arrived_at: string | null;
  started_at: string | null;
  ended_at: string | null;
  closed_at: string | null;
  reason_code: Motivo | null;
}
interface Ritardo { expected_start: string; expected_end: string; state: "assorbito" | "orario_mancato" | "rischio_turno" }
interface Persona { id: string; name: string }
interface Base {
  id: string;
  site_id: string;
  site_name: string;
  timezone: string;
  service_date: string;
  agreed_start: string;
  expected_start: string;
  delay: Ritardo | null;
  duration_s: number;
  patient_name: string | null;
  service_name: string;
  priority: "ordinaria" | "urgente";
  operators: Persona[];
  vehicle: { id: string; code: string } | null;
  execution_state: StatoEsecuzione;
  execution: Esecuzione | null;
  version: number;
}
export interface VoceAgenda extends Base { address: string; city: string }
export interface Agenda { items: VoceAgenda[]; truncated: boolean; as_of: string }
export interface Indirizzo {
  street: string; civic: string; city: string; postal_code: string | null; floor: string | null; lift: boolean | null; parking: string | null;
  intercom: string | null; access_notes: string | null; contact_name: string | null; contact_phone: string | null;
}
export interface Evento { id: string; event_type: Azione; occurred_at: string; operator_name: string; reason_code: Motivo | null; note: string | null }
export interface Visita extends Base {
  confirmation_state: "confermata" | "annullata";
  execution_events: Evento[];
  actions: Azione[];
  actions_from: string;
  address: Indirizzo;
  equipment: string[];
}

// --- Forma delle risposte: un campo inatteso non deve diventare uno stato mostrato come vero ---------------------------

const STATI = new Set<string>(["non_applicabile", "da_eseguire", "arrivata", "in_corso", "completata", "interrotta", "non_eseguita"]);
const AZIONI = new Set<string>(["arrivo", "inizio", "fine", "interruzione", "non_eseguita"]);
type Oggetto = Record<string, unknown>;
const oggetto = (v: unknown): v is Oggetto => typeof v === "object" && v !== null && !Array.isArray(v);
const istante = (v: unknown): v is string => typeof v === "string" && !Number.isNaN(Date.parse(v));
const istanteONullo = (v: unknown) => v === null || istante(v);
const testoONullo = (v: unknown) => v === null || typeof v === "string";
const testi = (o: Oggetto, ...chiavi: string[]) => chiavi.every((k) => typeof o[k] === "string");

function baseValida(v: unknown): v is Oggetto {
  if (!oggetto(v)) return false;
  const e = v["execution"];
  const d = v["delay"];
  return (
    testi(v, "id", "site_id", "site_name", "timezone", "service_name") && /^\d{4}-\d{2}-\d{2}$/.test(String(v["service_date"])) &&
    istante(v["agreed_start"]) && istante(v["expected_start"]) && testoONullo(v["patient_name"]) &&
    typeof v["duration_s"] === "number" && typeof v["version"] === "number" && (v["priority"] === "ordinaria" || v["priority"] === "urgente") &&
    STATI.has(String(v["execution_state"])) && Array.isArray(v["operators"]) && v["operators"].every((o) => oggetto(o) && testi(o, "id", "name")) &&
    (v["vehicle"] === null || (oggetto(v["vehicle"]) && testi(v["vehicle"], "code"))) &&
    (d === null || (oggetto(d) && istante(d["expected_start"]) && istante(d["expected_end"]))) &&
    (e === null || (oggetto(e) && ["arrived_at", "started_at", "ended_at", "closed_at"].every((k) => istanteONullo(e[k])) && testoONullo(e["reason_code"])))
  );
}
export function validaAgenda(corpo: unknown): Agenda | null {
  if (!oggetto(corpo) || !istante(corpo["as_of"]) || typeof corpo["truncated"] !== "boolean" || !Array.isArray(corpo["items"])) return null;
  return corpo["items"].every((v) => baseValida(v) && testi(v, "address", "city")) ? (corpo as unknown as Agenda) : null;
}
export function validaVisita(v: unknown): Visita | null {
  if (!baseValida(v)) return null;
  const a = v["address"];
  const ok =
    (v["confirmation_state"] === "confermata" || v["confirmation_state"] === "annullata") && istante(v["actions_from"]) &&
    Array.isArray(v["actions"]) && v["actions"].every((x) => AZIONI.has(String(x))) &&
    Array.isArray(v["equipment"]) && v["equipment"].every((x) => typeof x === "string") &&
    Array.isArray(v["execution_events"]) &&
    v["execution_events"].every((x) => oggetto(x) && testi(x, "id", "operator_name") && AZIONI.has(String(x["event_type"])) && istante(x["occurred_at"]) && testoONullo(x["reason_code"]) && testoONullo(x["note"])) &&
    oggetto(a) && testi(a, "street", "civic", "city") &&
    ["postal_code", "floor", "parking", "intercom", "access_notes", "contact_name", "contact_phone"].every((k) => testoONullo(a[k])) && (a["lift"] === null || typeof a["lift"] === "boolean");
  return ok ? (v as unknown as Visita) : null;
}

// --- Chiamate ----------------------------------------------------------------------------------------------------------

type Fetch = (input: string, init?: RequestInit) => Promise<Response>;
export type EsitoLettura<T> = { tipo: "ok"; dati: T } | { tipo: "rete" } | { tipo: "errore"; stato: number };
const CLIENT = { "X-HCM-Client": "android" };

export const ATTESA_MS = 20_000;

/** Con una rete pessima non si aspetta per sempre: oltre `ATTESA_MS` vale come senza rete. */
async function chiama(fetch: Fetch, url: string, init: RequestInit): Promise<{ r: Response; corpo: unknown } | null> {
  const c = new AbortController();
  let fine: ReturnType<typeof setTimeout> | undefined;
  // la corsa ferma l'attesa anche se è il rinnovo della sessione, dentro `fetch`, a non rispondere
  const scaduta = new Promise<null>((ok) => {
    fine = setTimeout(() => {
      c.abort();
      ok(null);
    }, ATTESA_MS);
  });
  const lettura = async () => {
    try {
      const r = await fetch(url, { ...init, signal: c.signal });
      return { r, corpo: (await r.json().catch(() => null)) as unknown };
    } catch {
      return null;
    }
  };
  try {
    return await Promise.race([lettura(), scaduta]);
  } finally {
    clearTimeout(fine);
  }
}

async function leggi<T>(fetch: Fetch, url: string, valida: (corpo: unknown) => T | null): Promise<EsitoLettura<T>> {
  const x = await chiama(fetch, url, { headers: CLIENT });
  if (x === null) return { tipo: "rete" };
  const { r } = x;
  if (!r.ok) return { tipo: "errore", stato: r.status };
  const dati = valida(x.corpo);
  return dati === null ? { tipo: "errore", stato: r.status } : { tipo: "ok", dati };
}
export const leggiAgenda = (fetch: Fetch, base: string, da: string, a: string) =>
  leggi(fetch, `${base}/api/v1/me/agenda?from=${encodeURIComponent(da)}&to=${encodeURIComponent(a)}`, validaAgenda);
export const leggiVisita = (fetch: Fetch, base: string, id: string) => leggi(fetch, `${base}/api/v1/me/visits/${encodeURIComponent(id)}`, validaVisita);

export interface Registrazione { azione: Azione; motivo?: Motivo; nota?: string }
export type EsitoRegistrazione = { tipo: "ok"; visita: Visita } | { tipo: "rete" } | { tipo: "rifiutata"; codice: string } | { tipo: "errore"; stato: number };

/** Lo stesso contenuto sulla stessa visita: la chiave con cui si ritrova l'id dell'invio dopo un errore di rete. */
export const chiaveInvio = (v: Pick<Visita, "id" | "version">, r: Registrazione) => JSON.stringify([v.id, v.version, r.azione, r.motivo ?? "", notaPulita(r.nota) ?? ""]);
export const NOTA_MASSIMA = 300;
export const notaPulita = (n: string | undefined) => n?.trim().replace(/\s+/g, " ") || undefined;

export async function registra(fetch: Fetch, base: string, v: Pick<Visita, "id" | "version">, r: Registrazione, clientEventId: string): Promise<EsitoRegistrazione> {
  const nota = notaPulita(r.nota);
  const corpo = { action: r.azione, observed_version: v.version, client_event_id: clientEventId, ...(r.motivo ? { reason: r.motivo } : {}), ...(nota ? { note: nota } : {}) };
  const x = await chiama(fetch, `${base}/api/v1/me/visits/${encodeURIComponent(v.id)}/events`, { method: "POST", headers: { "content-type": "application/json", ...CLIENT }, body: JSON.stringify(corpo) });
  if (x === null) return { tipo: "rete" };
  const { r: risposta, corpo: dati } = x;
  if (risposta.status === 409) return { tipo: "rifiutata", codice: oggetto(dati) && typeof dati["code"] === "string" ? dati["code"] : "" };
  if (!risposta.ok) return { tipo: "errore", stato: risposta.status };
  const visita = oggetto(dati) ? validaVisita(dati["visit"]) : null;
  // registrata, ma la risposta non si legge: non e un fallimento, la visita si rilegge
  return visita === null ? { tipo: "rifiutata", codice: "da_rileggere" } : { tipo: "ok", visita };
}

export function testoEsito(e: Exclude<EsitoRegistrazione, { tipo: "ok" }>): string {
  if (e.tipo === "rete") return "La sede non ha risposto: non so se la registrazione è arrivata. Riprova quando c'è rete, non si registra due volte.";
  if (e.tipo === "errore") return e.stato === 404 || e.stato === 403 ? "Questa visita non è più tua: torna all'agenda." : "Registrazione non riuscita. Riprova.";
  switch (e.codice) {
    case "azione_non_ammessa":
      return "Qualcuno della squadra l'ha già registrato: controlla lo stato qui sotto.";
    case "visita_cambiata":
      return "La sede ha cambiato la visita: rileggi i dati e riprova.";
    case "giro_non_partito":
      return "È troppo presto: puoi registrare dalla partenza prevista del giro.";
    case "registrazione_scaduta":
      return "È passato troppo tempo: chiama la sede.";
    case "altra_visita_aperta":
      return "La squadra ha un'altra visita aperta: chiudi prima quella.";
    case "da_rileggere":
      return "Controlla lo stato della visita qui sotto.";
    default:
      return "Registrazione non riuscita. Riprova.";
  }
}

// --- Testi -------------------------------------------------------------------------------------------------------------

const TESTO_STATO: Record<StatoEsecuzione, string> = {
  non_applicabile: "Annullata", da_eseguire: "Da fare", arrivata: "Arrivati dal paziente", in_corso: "In corso", completata: "Completata", interrotta: "Interrotta", non_eseguita: "Non eseguita",
};
export const testoStato = (s: StatoEsecuzione) => TESTO_STATO[s];
export const aperta = (s: StatoEsecuzione) => s === "arrivata" || s === "in_corso";
export const chiusa = (s: StatoEsecuzione) => s === "completata" || s === "interrotta" || s === "non_eseguita";

const TESTO_MOTIVO: Record<Motivo, string> = {
  paziente_assente: "Il paziente non c'è", contatto_non_riuscito: "Non riesco a contattarlo", paziente_rifiuta: "Il paziente rifiuta", accesso_impossibile: "Non si riesce a entrare", attrezzatura_mancante: "Manca un'attrezzatura",
  paziente: "Per il paziente", attrezzatura: "Per l'attrezzatura", operatore: "Per un operatore", ambiente: "Per l'ambiente", altro: "Altro",
};
export const testoMotivo = (m: Motivo) => TESTO_MOTIVO[m];
export const MOTIVI: Record<"non_eseguita" | "interruzione", readonly Motivo[]> = {
  non_eseguita: ["paziente_assente", "contatto_non_riuscito", "paziente_rifiuta", "accesso_impossibile", "attrezzatura_mancante", "altro"],
  interruzione: ["paziente", "attrezzatura", "operatore", "ambiente", "altro"],
};
/** Dopo un errore di rete: la visita riletta mostra che l'azione era arrivata lo stesso. */
export function giaRegistrata(prima: Pick<Visita, "execution_events">, dopo: Pick<Visita, "execution_events">, azione: Azione): boolean {
  const note = new Set(prima.execution_events.map((e) => e.id));
  return dopo.execution_events.some((e) => e.event_type === azione && !note.has(e.id));
}
/** Che cosa manca prima di poter registrare; null se è tutto a posto. */
export function mancanza(r: Registrazione): string | null {
  if (r.azione !== "non_eseguita" && r.azione !== "interruzione") return null;
  if (r.motivo === undefined) return "Scegli il motivo.";
  return r.azione === "interruzione" && r.motivo === "altro" && notaPulita(r.nota) === undefined ? "Scrivi in breve che cosa è successo." : null;
}
export const TITOLO_AZIONE: Record<Azione, string> = {
  arrivo: "Confermare l'arrivo", inizio: "Iniziare la visita", fine: "Terminare la visita", interruzione: "Interrompere la visita", non_eseguita: "Segnare come non eseguita",
};
export const FATTO: Record<Azione, string> = {
  arrivo: "Fatto: arrivo registrato.", inizio: "Fatto: visita iniziata.", fine: "Fatto: visita completata.", interruzione: "Fatto: visita interrotta, la sede lo vede.", non_eseguita: "Fatto: visita non eseguita, la sede lo vede.",
};
const EVENTO: Record<Azione, string> = { arrivo: "Arrivo", inizio: "Inizio", fine: "Fine", interruzione: "Interrotta", non_eseguita: "Non eseguita" };
export const testoEvento = (e: Evento, fuso: string) => `${EVENTO[e.event_type]} alle ${ora(e.occurred_at, fuso)}, registrato da ${e.operator_name}${e.reason_code ? `. ${testoMotivo(e.reason_code)}` : ""}${e.note ? `. ${e.note}` : ""}`;

/** La principale sta da sola in basso: arrivo, poi inizio, poi fine. Le altre sono secondarie. */
export function dividiAzioni(azioni: readonly Azione[]): { principale: Azione | undefined; altre: Azione[] } {
  const principale = (["arrivo", "inizio", "fine"] as const).find((a) => azioni.includes(a));
  return { principale, altre: azioni.filter((a) => a !== principale) };
}

/** Quando comincia davvero, se è diverso dall'orario concordato (l'accordo col paziente resta quello). */
export function previsto(v: Pick<Base, "agreed_start" | "expected_start" | "delay">): string | undefined {
  const quando = v.delay !== null && Date.parse(v.delay.expected_start) > Date.parse(v.expected_start) ? v.delay.expected_start : v.expected_start;
  return Date.parse(quando) >= Date.parse(v.agreed_start) + 60_000 ? quando : undefined;
}
export const fineConcordata = (v: Pick<Base, "agreed_start" | "duration_s">) => Date.parse(v.agreed_start) + v.duration_s * 1000;
export const orario = (v: Pick<Base, "agreed_start" | "duration_s" | "timezone">) => `${ora(v.agreed_start, v.timezone)}–${ora(fineConcordata(v), v.timezone)}`;

/** Google Maps con il solo indirizzo: mai il nome del paziente né altro della visita (REQ-OPS-013). Si apre solo se lo si tocca. */
export const linkNavigazione = (a: Pick<Indirizzo, "street" | "civic" | "city" | "postal_code">) =>
  `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent([`${a.street} ${a.civic}`, `${a.postal_code ?? ""} ${a.city}`.trim()].join(", "))}`;
/** Numero da comporre: solo cifre e il + iniziale. Undefined se non è un numero. */
export function linkTelefono(numero: string | null): string | undefined {
  const n = (numero ?? "").replace(/[^\d+]/g, "");
  return /^\+?\d{3,15}$/.test(n) ? `tel:${n}` : undefined;
}

// --- Viste dell'agenda ---------------------------------------------------------------------------------------------------

export type Vista = "giorno" | "settimana" | "mese";
export type Filtro = "tutte" | "da_fare" | "concluse";
export const INDIETRO = 31;
export const AVANTI = 90;

/** I giorni mostrati. La vista del giorno, se è oggi, legge anche i prossimi per trovare la prossima visita. */
export function giorniVista(vista: Vista, giorno: string): string[] {
  if (vista === "giorno") return [giorno];
  if (vista === "settimana") return giorniDa(lunedi(giorno), 7);
  return giorniDa(lunedi(primoDelMese(giorno)), 42);
}
/** Periodo da chiedere, dentro i limiti del server; undefined se è tutto fuori. */
export function periodo(vista: Vista, giorno: string, oggi: string): { da: string; a: string } | undefined {
  const g = giorniVista(vista, giorno);
  const fine = vista === "giorno" && giorno === oggi ? piuGiorni(oggi, 7) : g[g.length - 1]!;
  // oggi si legge anche ieri: una visita aperta prima di mezzanotte va ancora chiusa
  const inizio = vista === "giorno" && giorno === oggi ? piuGiorni(oggi, -1) : g[0]!;
  const da = inizio < piuGiorni(oggi, -INDIETRO) ? piuGiorni(oggi, -INDIETRO) : inizio;
  const a = fine > piuGiorni(oggi, AVANTI) ? piuGiorni(oggi, AVANTI) : fine;
  return da <= a ? { da, a } : undefined;
}
export const sposta = (vista: Vista, giorno: string, verso: 1 | -1) => (vista === "mese" ? piuMesi(giorno, verso) : piuGiorni(giorno, verso * (vista === "settimana" ? 7 : 1)));

const senzaAccenti = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
/** Ogni parola cercata deve comparire nel paziente, nella prestazione, nell'indirizzo o nello stato. */
export function filtra(voci: readonly VoceAgenda[], cerca: string, filtro: Filtro): VoceAgenda[] {
  const parole = senzaAccenti(cerca).split(/\s+/).filter(Boolean);
  return voci.filter((v) => {
    if (filtro !== "tutte" && chiusa(v.execution_state) !== (filtro === "concluse")) return false;
    const dove = senzaAccenti(`${v.patient_name ?? ""} ${v.service_name} ${v.address} ${v.city} ${testoStato(v.execution_state)}`);
    return parole.every((p) => dove.includes(p));
  });
}
const DI_IERI_MS = 2 * 3_600_000;
/** Quella da guardare adesso: la visita aperta, anche di ieri, altrimenti la prima ancora da fare. Di una visita di ieri si
 * tiene conto solo se doveva finire da meno di due ore: chi è in ritardo a mezzanotte la ritrova. */
export function prossima(voci: readonly VoceAgenda[], adesso: number, oggi: string): VoceAgenda | undefined {
  return voci.find((v) => aperta(v.execution_state)) ?? voci.find((v) => v.execution_state === "da_eseguire" && fineConcordata(v) + (v.service_date >= oggi ? 12 * 3_600_000 : DI_IERI_MS) >= adesso);
}
