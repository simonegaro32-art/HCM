/**
 * Agenda dell'operatore e scheda della visita (W-HUB-031, W-APP-001/002/003, W-OPS-005/006, W-HUB-023, DEC-145…147). Logica pura,
 * senza moduli nativi: lettura di `GET /me/agenda` e `GET /me/visits/{id}`, regole e testi. Le registrazioni partono dalla coda
 * (`lavoro/lavoro-pura.ts`): prima si salvano sul telefono, poi si inviano.
 *
 * - Sola lettura per la pianificazione: da qui nessun orario cambia.
 * - Che cosa si può registrare adesso si calcola con le stesse regole del server (`azioniAmmesse`), così vale anche senza rete; chi
 *   decide davvero resta il server.
 * - Nessun conteggio del lavoro svolto (REQ-APP-012).
 */
import { chiama, type Fetch } from "../rete-pura";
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
  /** Cambiano quando la sede corregge gli orari o riapre la visita (DEC-157, DEC-158). Assenti nelle copie di versioni vecchie. */
  revision?: number;
  corrected?: boolean;
  reopened_at?: string | null;
}
/** `in_attesa_comunicazione`: la sede deve prima sentire chi aveva la visita: non sa che è di altri, oppure ha registrato qualcosa. `non_fattibile`: avvisato, ma così non si può fare. */
export type StatoAssegnazione = "non_applicabile" | "eseguibile" | "in_attesa_comunicazione" | "non_fattibile";
interface Ritardo { expected_start: string; expected_end: string; state: "assorbito" | "orario_mancato" | "rischio_turno"; /** C'è il tempo di rientrare in sede prima di questa visita. Assente nelle copie salvate da versioni vecchie. */ return_to_site_possible?: boolean }
/** Gradi: `x` est, `y` nord. */
export interface Punto { x: number; y: number }
/** L'indirizzo proposto dalla squadra per questa visita, o già corretto dalla sede dopo l'accordo (DEC-167): ci si va subito. Testo nullo: cambia solo il punto. */
export interface Correzione { street: string | null; civic: string | null; city: string | null; /** Assente nelle copie salvate da versioni vecchie. */ postal_code?: string | null; coordinates: Punto | null; state: "in_attesa" | "approvata" }
/** Il giro previsto, nell'ordine deciso dalla sede. Distanze in linea d'aria, nulle se manca un punto. */
export interface Giro {
  id: string; site_id: string; timezone: string; site_coordinates: Punto | null; departure: string; planned_return: string; expected_return: string;
  stops: { visit_id: string; travel_s: number; distance_m: number | null }[]; return_travel_s: number; return_distance_m: number | null;
}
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
  /** Assente nelle copie salvate da versioni vecchie. */
  assignment_execution_state?: StatoAssegnazione;
  /** Impronta di ciò che l'operatore legge (orario, luogo, squadra, materiale): se cambia, la visita è «Modificata». */
  revision: string;
  modified: boolean;
  version: number;
  /** Assenti nelle copie salvate da versioni vecchie. */
  coordinates?: Punto | null;
  address_proposal?: Correzione | null;
}
export interface VoceAgenda extends Base { address: string; city: string }
export interface Agenda { items: VoceAgenda[]; truncated: boolean; as_of: string; /** Assente nelle copie salvate da versioni vecchie. */ routes?: Giro[] }
export interface Indirizzo {
  street: string; civic: string; city: string; postal_code: string | null; floor: string | null; lift: boolean | null; parking: string | null;
  intercom: string | null; access_notes: string | null; contact_name: string | null; contact_phone: string | null;
}
export interface Evento { id: string; event_type: Azione; occurred_at: string; operator_name: string; reason_code: Motivo | null; note: string | null; /** Quando è arrivato alla sede; `null` se la registrazione è ancora sul telefono. */ received_at: string | null; /** Una fine tolta dalla sede riaprendo la visita. */ invalidated?: boolean }
export interface Visita extends Base {
  confirmation_state: "confermata" | "annullata";
  execution_events: Evento[];
  actions_from: string;
  /** Oltre questo istante una visita ancora da fare non si registra più; null: qui non si registra nulla. */
  actions_until: string | null;
  agreement_revision: number;
  address: Indirizzo;
  equipment: string[];
  /** Istruzioni della sede per chi va (DEC-155). Assente nelle copie salvate da versioni vecchie. La nota interna qui non arriva mai. */
  instructions?: string | null;
}

// --- Forma delle risposte: un campo inatteso non deve diventare uno stato mostrato come vero ---------------------------

const STATI = new Set<string>(["non_applicabile", "da_eseguire", "arrivata", "in_corso", "completata", "interrotta", "non_eseguita"]);
const ASSEGNAZIONI = new Set<unknown>([undefined, "non_applicabile", "eseguibile", "in_attesa_comunicazione", "non_fattibile"]);
const AZIONI = new Set<string>(["arrivo", "inizio", "fine", "interruzione", "non_eseguita"]);
type Oggetto = Record<string, unknown>;
const oggetto = (v: unknown): v is Oggetto => typeof v === "object" && v !== null && !Array.isArray(v);
const istante = (v: unknown): v is string => typeof v === "string" && !Number.isNaN(Date.parse(v));
const istanteONullo = (v: unknown) => v === null || istante(v);
const testoONullo = (v: unknown) => v === null || typeof v === "string";
const testi = (o: Oggetto, ...chiavi: string[]) => chiavi.every((k) => typeof o[k] === "string");

const numero = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const puntoONiente = (v: unknown) => v === undefined || v === null || (oggetto(v) && numero(v["x"]) && numero(v["y"]));
const correzioneONiente = (v: unknown) => v === undefined || v === null || (oggetto(v) && ["street", "civic", "city"].every((k) => testoONullo(v[k])) && (v["postal_code"] === undefined || testoONullo(v["postal_code"])) && puntoONiente(v["coordinates"]) && (v["state"] === "in_attesa" || v["state"] === "approvata"));
const giroValido = (v: unknown) =>
  oggetto(v) && testi(v, "id", "site_id", "timezone") && puntoONiente(v["site_coordinates"]) && ["departure", "planned_return", "expected_return"].every((k) => istante(v[k])) && numero(v["return_travel_s"]) && (v["return_distance_m"] === null || numero(v["return_distance_m"])) &&
  Array.isArray(v["stops"]) && v["stops"].every((t) => oggetto(t) && testi(t, "visit_id") && numero(t["travel_s"]) && (t["distance_m"] === null || numero(t["distance_m"])));

function baseValida(v: unknown): v is Oggetto {
  if (!oggetto(v)) return false;
  const e = v["execution"];
  const d = v["delay"];
  return (
    testi(v, "id", "site_id", "site_name", "timezone", "service_name") && /^\d{4}-\d{2}-\d{2}$/.test(String(v["service_date"])) &&
    istante(v["agreed_start"]) && istante(v["expected_start"]) && testoONullo(v["patient_name"]) &&
    typeof v["duration_s"] === "number" && typeof v["revision"] === "string" && typeof v["modified"] === "boolean" && typeof v["version"] === "number" && (v["priority"] === "ordinaria" || v["priority"] === "urgente") &&
    STATI.has(String(v["execution_state"])) && ASSEGNAZIONI.has(v["assignment_execution_state"]) && Array.isArray(v["operators"]) && v["operators"].every((o) => oggetto(o) && testi(o, "id", "name")) &&
    puntoONiente(v["coordinates"]) && correzioneONiente(v["address_proposal"]) &&
    (v["vehicle"] === null || (oggetto(v["vehicle"]) && testi(v["vehicle"], "code"))) &&
    (d === null || (oggetto(d) && istante(d["expected_start"]) && istante(d["expected_end"]) && ["undefined", "boolean"].includes(typeof d["return_to_site_possible"]))) &&
    (e === null || (oggetto(e) && ["arrived_at", "started_at", "ended_at", "closed_at"].every((k) => istanteONullo(e[k])) && testoONullo(e["reason_code"]) &&
      ["undefined", "number"].includes(typeof e["revision"]) && ["undefined", "boolean"].includes(typeof e["corrected"]) && (e["reopened_at"] === undefined || istanteONullo(e["reopened_at"]))))
  );
}
export function validaAgenda(corpo: unknown): Agenda | null {
  if (!oggetto(corpo) || !istante(corpo["as_of"]) || typeof corpo["truncated"] !== "boolean" || !Array.isArray(corpo["items"])) return null;
  if (corpo["routes"] !== undefined && !(Array.isArray(corpo["routes"]) && corpo["routes"].every(giroValido))) return null;
  return corpo["items"].every((v) => baseValida(v) && testi(v, "address", "city")) ? (corpo as unknown as Agenda) : null;
}
export function validaVisita(v: unknown): Visita | null {
  if (!baseValida(v)) return null;
  const a = v["address"];
  const ok =
    (v["confirmation_state"] === "confermata" || v["confirmation_state"] === "annullata") && istante(v["actions_from"]) &&
    istanteONullo(v["actions_until"]) && typeof v["agreement_revision"] === "number" &&
    Array.isArray(v["equipment"]) && v["equipment"].every((x) => typeof x === "string") &&
    (v["instructions"] === undefined || testoONullo(v["instructions"])) &&
    Array.isArray(v["execution_events"]) &&
    v["execution_events"].every((x) => oggetto(x) && testi(x, "id", "operator_name") && AZIONI.has(String(x["event_type"])) && istante(x["occurred_at"]) && testoONullo(x["reason_code"]) && testoONullo(x["note"]) && istanteONullo(x["received_at"]) && ["undefined", "boolean"].includes(typeof x["invalidated"])) &&
    oggetto(a) && testi(a, "street", "civic", "city") &&
    ["postal_code", "floor", "parking", "intercom", "access_notes", "contact_name", "contact_phone"].every((k) => testoONullo(a[k])) && (a["lift"] === null || typeof a["lift"] === "boolean");
  return ok ? (v as unknown as Visita) : null;
}

// --- Chiamate ----------------------------------------------------------------------------------------------------------

export type EsitoLettura<T> = { tipo: "ok"; dati: T } | { tipo: "rete" } | { tipo: "errore"; stato: number };
const CLIENT = { "X-HCM-Client": "android" };

async function leggi<T>(fetch: Fetch, url: string, valida: (corpo: unknown) => T | null): Promise<EsitoLettura<T>> {
  const x = await chiama(fetch, url, { headers: CLIENT });
  if (x === null) return { tipo: "rete" };
  const { r } = x;
  if (!r.ok) return { tipo: "errore", stato: r.status };
  const dati = valida(x.corpo);
  return dati === null ? { tipo: "errore", stato: r.status } : { tipo: "ok", dati };
}
/**
 * `copia`: questa risposta si salva sul telefono; `noto` è l'`as_of`, uguale a come è arrivato, dell'ultima salvata per intero: così la
 * sede sa che cosa è arrivato (DEC-160). Le schermate che leggono soltanto non lo mandano.
 */
export const leggiAgenda = (fetch: Fetch, base: string, da: string, a: string, copia?: { noto: string | null }) =>
  leggi(fetch, `${base}/api/v1/me/agenda?from=${encodeURIComponent(da)}&to=${encodeURIComponent(a)}${copia ? `&keep=true${copia.noto === null ? "" : `&known_as_of=${encodeURIComponent(copia.noto)}`}` : ""}`, validaAgenda);
export const leggiVisita = (fetch: Fetch, base: string, id: string) => leggi(fetch, `${base}/api/v1/me/visits/${encodeURIComponent(id)}`, validaVisita);

/** Dice alla sede che l'operatore ha aperto la visita modificata. Se non arriva si ripete alla prossima lettura; se intanto la visita
 * è cambiata ancora il server lo rifiuta, e resta «Modificata». */
export async function segnaAperta(fetch: Fetch, base: string, id: string, revision: string): Promise<void> {
  await chiama(fetch, `${base}/api/v1/me/visits/${encodeURIComponent(id)}/detail-opened`, { method: "POST", headers: { "content-type": "application/json", ...CLIENT }, body: JSON.stringify({ revision }) });
}

// --- Regole (le stesse di backend/src/hcm_backend/esecuzione.py) --------------------------------------------------------

export interface Registrazione { azione: Azione; motivo?: Motivo; nota?: string }
export const NOTA_MASSIMA = 300;
export const notaPulita = (n: string | undefined) => n?.trim().replace(/\s+/g, " ") || undefined;

const TRANSIZIONI: Partial<Record<StatoEsecuzione, Partial<Record<Azione, StatoEsecuzione>>>> = {
  da_eseguire: { arrivo: "arrivata", non_eseguita: "non_eseguita" },
  arrivata: { inizio: "in_corso", non_eseguita: "non_eseguita" },
  in_corso: { fine: "completata", interruzione: "interrotta" },
};
export const statoDopo = (s: StatoEsecuzione, a: Azione): StatoEsecuzione | undefined => TRANSIZIONI[s]?.[a];

/** Che cosa si può registrare a quest'ora (ora del server stimata). */
export function azioniAmmesse(v: Pick<Visita, "confirmation_state" | "execution_state" | "actions_from" | "actions_until" | "assignment_execution_state">, adesso: number): Azione[] {
  if (v.confirmation_state !== "confermata" || v.actions_until === null || adesso < Date.parse(v.actions_from)) return [];
  if (v.execution_state === "da_eseguire" && adesso > Date.parse(v.actions_until)) return [];
  if (ferma(v) !== null) return [];
  return Object.keys(TRANSIZIONI[v.execution_state] ?? {}) as Azione[];
}
/** Perché la squadra non può ancora cominciare, e che cosa fare (CON-02, DEC-159); null se può. Una visita cominciata si finisce. */
export function ferma(v: Pick<Base, "execution_state" | "assignment_execution_state">): string | null {
  if (v.execution_state !== "da_eseguire") return null;
  if (v.assignment_execution_state === "in_attesa_comunicazione") return "Non cominciare ancora: la sede deve prima sentire chi aveva questa visita. Chiama la sede.";
  return v.assignment_execution_state === "non_fattibile" ? "Non cominciare: la visita così non si può fare. Chiama la sede." : null;
}
/** Che cosa ha cambiato la sede dopo la chiusura: gli orari o la visita riaperta. */
export function cambiataDopo(v: Pick<Base, "execution" | "execution_state" | "timezone">): string | null {
  const e = v.execution;
  if (e?.reopened_at && aperta(v.execution_state)) return `La sede ha riaperto questa visita alle ${ora(e.reopened_at, v.timezone)}: quando finite, registrate di nuovo la fine.`;
  if (e?.corrected !== true || !e.arrived_at || !e.started_at || !e.ended_at) return null;
  return `Orari corretti dalla sede: arrivo ${ora(e.arrived_at, v.timezone)}, inizio ${ora(e.started_at, v.timezone)}, fine ${ora(e.ended_at, v.timezone)}.`;
}

/** Perché la sede non ha preso una registrazione, e che cosa fare. */
export function testoRespinta(codice: string): string {
  switch (codice) {
    case "azione_non_ammessa":
      return "Per la sede la visita era già in un altro stato.";
    case "visita_cambiata":
      return "La sede aveva cambiato la visita.";
    case "giro_non_partito":
      return "L'ora registrata è prima della partenza del giro.";
    case "registrazione_scaduta":
      return "È passato troppo tempo dalla visita.";
    case "altra_visita_aperta":
      return "La squadra aveva un'altra visita aperta.";
    case "non_assegnata":
      return "La visita non era più tua.";
    case "ora_non_valida":
      return "L'ora registrata non torna: controlla l'orologio del telefono.";
    case "titolo_non_valido":
      return "Il lavoro senza rete non era più valido.";
    case "assegnazione_non_eseguibile":
      return "La sede doveva ancora avvisare chi aveva la visita prima.";
    case "telefono_revocato":
      return "L'accesso di questo telefono era stato chiuso prima dell'invio.";
    case "conversazione_non_disponibile":
      return "Quando è arrivato lavoravi già in un'altra sede.";
    case "destinatario_non_attivo":
    case "destinatario_non_disponibile":
      return "Quella persona non riceve più messaggi in questa sede: scrivi all'ufficio.";
    case "permesso_negato":
      return "Il tuo accesso non lo consente più.";
    default:
      return "La sede non ha potuto leggerla.";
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
/** Che cosa manca prima di poter registrare; null se è tutto a posto. */
export function mancanza(r: Registrazione): string | null {
  if (r.azione !== "non_eseguita" && r.azione !== "interruzione") return null;
  if (r.motivo === undefined) return "Scegli il motivo.";
  return r.azione === "interruzione" && r.motivo === "altro" && notaPulita(r.nota) === undefined ? "Scrivi in breve che cosa è successo." : null;
}
export const TITOLO_AZIONE: Record<Azione, string> = {
  arrivo: "Confermare l'arrivo", inizio: "Iniziare la visita", fine: "Terminare la visita", interruzione: "Interrompere la visita", non_eseguita: "Segnare come non eseguita",
};
const FATTO: Record<Azione, string> = {
  arrivo: "Fatto: arrivo registrato.", inizio: "Fatto: visita iniziata.", fine: "Fatto: visita completata.", interruzione: "Fatto: visita interrotta.", non_eseguita: "Fatto: visita non eseguita.",
};
/** `inviata`: la sede l'ha ricevuta. `in_corso`: si sta inviando. `in_attesa`: è al sicuro sul telefono. */
export const testoFatto = (a: Azione, invio: "inviata" | "in_corso" | "in_attesa") =>
  `${FATTO[a]}${invio === "in_attesa" ? " È salvata sul telefono e parte da sola appena c'è rete." : invio === "inviata" && (a === "interruzione" || a === "non_eseguita") ? " La sede lo vede." : ""}`;
export const EVENTO: Record<Azione, string> = { arrivo: "Arrivo", inizio: "Inizio", fine: "Fine", interruzione: "Interrotta", non_eseguita: "Non eseguita" };
/** Con la rete arriva in pochi secondi: oltre due minuti la registrazione era rimasta sul telefono. */
const arrivataDopo = (e: Evento) => e.received_at !== null && Date.parse(e.received_at) - Date.parse(e.occurred_at) > 120_000;
export const testoEvento = (e: Evento, fuso: string) => `${EVENTO[e.event_type]} alle ${ora(e.occurred_at, fuso)}, registrato da ${e.operator_name}${arrivataDopo(e) ? ` senza rete, arrivato alla sede alle ${ora(e.received_at as string, fuso)}` : ""}${e.reason_code ? `. ${testoMotivo(e.reason_code)}` : ""}${e.note ? `. ${e.note}` : ""}${e.invalidated === true ? ". Non vale più: la sede ha riaperto la visita" : ""}`;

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
/** Il consiglio di rientrare in sede vale solo finché la visita è ancora da fare (W-OPS-002, DEC-153). */
export const rientroPossibile = (v: Pick<Base, "delay" | "execution_state">) => v.execution_state === "da_eseguire" && v.delay?.return_to_site_possible === true;
export const fineConcordata = (v: Pick<Base, "agreed_start" | "duration_s">) => Date.parse(v.agreed_start) + v.duration_s * 1000;
export const orario = (v: Pick<Base, "agreed_start" | "duration_s" | "timezone">) => `${ora(v.agreed_start, v.timezone)}–${ora(fineConcordata(v), v.timezone)}`;

/**
 * Google Maps con il solo indirizzo: mai il nome del paziente né altro della visita (REQ-OPS-013). Si apre solo se lo si tocca.
 * Con una correzione si va lì, anche prima che la sede decida (REQ-OPS-012): al punto se c'è, altrimenti al testo proposto.
 */
export function linkNavigazione(a: Pick<Indirizzo, "street" | "civic" | "city" | "postal_code">, c?: Correzione | null): string {
  const dove = c?.coordinates ? `${c.coordinates.y},${c.coordinates.x}` : c?.street ? `${c.street} ${c.civic ?? ""}`.trim() + `, ${c.city ?? a.city}` : [`${a.street} ${a.civic}`.trim(), `${a.postal_code ?? ""} ${a.city}`.trim()].join(", ");
  return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(dove)}`;
}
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
export function filtra<T extends VoceAgenda>(voci: readonly T[], cerca: string, filtro: Filtro): T[] {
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
export function prossima<T extends VoceAgenda>(voci: readonly T[], adesso: number, oggi: string): T | undefined {
  return voci.find((v) => aperta(v.execution_state)) ?? voci.find((v) => v.execution_state === "da_eseguire" && fineConcordata(v) + (v.service_date >= oggi ? 12 * 3_600_000 : DI_IERI_MS) >= adesso);
}
