// Server finto dell'hub amministrativo: pagina iniziale, visite, storia, ricerca, bozze, viste e presenza. Con stato, versioni e
// If-Match come il server vero. Dati sintetici, nessuna rete. Senza opzioni e una sede vuota: gli altri server finti lo usano
// per rispondere alle chiamate che ogni pagina di lavoro fa comunque.
import type { components } from "@hcm/api-types";
import { NOMI, OPA, POSTO, VEA, VEB, VIS } from "./datiVisite";

type S = components["schemas"];
export type Visita = S["VisRiga"];
export const RIC = "e0000000-0000-4000-8000-000000000002";
export const PAZ = "90000000-0000-4000-8000-000000000001";
export const IO = "22222222-2222-4222-8222-222222222222";

const json = (stato: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status: stato, headers: { "Content-Type": "application/json" } });
const problema = (stato: number, code: string) => json(stato, { type: "about:blank", title: code, status: stato, code, correlation_id: "c-1" });

export const visita = (over: Partial<Visita> = {}): Visita => ({
  id: VIS, occurrence_id: "f0000000-0000-4000-8000-000000000001", request_id: RIC, patient_id: PAZ, patient_name: "Rosa Bianchi", service_name: "Medicazione", priority: "ordinaria",
  agreed_start: "2026-12-21T08:00:00Z", duration_s: 1800, confirmation_state: "confermata", feasibility_state: "fattibile", feasibility_reasons: [], open_conflicts: 0, address_changed: false,
  assignment_execution_state: "non_applicabile", execution_state: "da_eseguire", execution: null, delivery_state: "non_applicabile", operator_ids: [OPA], operators: [{ id: OPA, name: "Anna Neri" }], vehicle: { id: VEA, code: "MEZZO-1" }, version: 1, delay: null, expected_start: over.agreed_start ?? "2026-12-21T08:00:00Z", ...over,
});
export const evento = (over: Partial<S["EventoStoricoPubblico"]> = {}): S["EventoStoricoPubblico"] => ({
  id: "d1000000-0000-4000-8000-000000000001", site_id: "aaaaaaaa-0000-4000-8000-00000000000a", aggregate_type: "visita", aggregate_id: VIS, event_type: "visita.modificata", occurred_at: "2026-12-14T09:00:00Z",
  actor_account_id: IO, reason_code: "richiesta_paziente", correlation_id: "c", corrects_event_id: null, before_after_minimal: { before: { inizio: "2026-12-21t07:00z", veicolo: VEA }, after: { inizio: "2026-12-21t08:00z", veicolo: VEB } }, ...over,
} as S["EventoStoricoPubblico"]);

export const avviso = (n: number, over: Partial<S["NotAvviso"]> = {}): S["NotAvviso"] => ({
  id: `ab000000-0000-4000-8000-${String(n).padStart(12, "0")}`, site_id: "aaaaaaaa-0000-4000-8000-00000000000a", site_name: "Sede Alfa", timezone: "Europe/Rome", category: "segnalazione", code: "imprevisto_segnalato", cause_code: null, severity: "importante", state: "aperto",
  count: 1, occurrences: 1, visits: [{ visit_id: VIS, request_id: null, starts_at: "2026-12-21T08:00:00Z" }], operator_id: OPA, operator_name: "Neri Anna", vehicle_id: null, vehicle_code: null, request_id: null,
  report: { reason_code: "traffico", note: "Strada chiusa", occurred_at: "2026-12-14T08:00:00Z", received_at: "2026-12-14T08:00:05Z", operator_absent: false }, first_at: "2026-12-14T08:00:05Z", last_at: "2026-12-14T08:00:05Z", read: false, can_resolve: true, resolved_at: null, vehicle_return: null, ...over,
});

const tappa = (n: number, x: number, y: number, over: Partial<S["MapTappa"]> = {}): S["MapTappa"] => ({ visit_id: `c6000000-0000-4000-8000-00000000000${n}`, coordinates: { x, y }, agreed_start: `2026-12-14T0${6 + n}:00:00Z`, expected_start: `2026-12-14T0${6 + n}:00:00Z`, execution_state: "da_eseguire", patient_name: `Paziente ${n}`, ...over });
/** Un mezzo in ritardo che impedisce l'uscita dopo, uno col segnale vecchio, uno senza segnale. */
export const mappa = (over: Partial<S["MapMappa"]> = {}): S["MapMappa"] => ({
  site_name: "Sede Alfa", timezone: "Europe/Rome", site_coordinates: { x: 9.19, y: 45.46 }, stale_after_minutes: 10, simulated: true, as_of: "2026-12-14T09:05:00Z",
  vehicles: [
    { vehicle_id: VEA, code: "MEZZO-1", signal: { coordinates: { x: 9.21, y: 45.47 }, observed_at: "2026-12-14T09:04:00Z", stale: false, source: "simulata" },
      route: { id: "c7000000-0000-4000-8000-000000000001", planned_departure: "2026-12-14T06:30:00Z", planned_return: "2026-12-14T09:00:00Z", expected_return: "2026-12-14T09:40:00Z", next_departure: "2026-12-14T09:30:00Z", late: true, conflict: true, team: [{ id: OPA, name: "Neri Anna" }],
        stops: [tappa(1, 9.2, 45.48, { execution_state: "completata" }), tappa(2, 9.22, 45.47, { execution_state: "in_corso", expected_start: "2026-12-14T08:40:00Z" })] } },
    { vehicle_id: VEB, code: "MEZZO-2", signal: { coordinates: { x: 9.17, y: 45.45 }, observed_at: "2026-12-14T08:30:00Z", stale: true, source: "simulata" },
      route: { id: "c7000000-0000-4000-8000-000000000002", planned_departure: "2026-12-14T07:00:00Z", planned_return: "2026-12-14T10:00:00Z", expected_return: "2026-12-14T10:00:00Z", next_departure: null, late: false, conflict: false, team: [], stops: [tappa(3, 0, 0, { coordinates: null, patient_name: null })] } },
    { vehicle_id: "b0000000-0000-4000-8000-000000000003", code: "MEZZO-3", signal: null, route: null },
  ], ...over,
});
export const proposta = (over: Partial<S["CorProposta"]> = {}): S["CorProposta"] => ({
  id: "c8000000-0000-4000-8000-000000000001", visit_id: VIS, agreed_start: "2026-12-14T08:00:00Z", patient_id: PAZ, patient_name: "Rosa Bianchi", patient_version: 3, operator_name: "Neri Anna",
  current: { street: "Via Prova", civic: "1", city: "Milano", postal_code: "20100", coordinates: { east: 9.19, north: 45.46 } }, proposed: { street: "Via Prova", civic: "10", city: "Milano", postal_code: "20100", coordinates: { east: 9.2, north: 45.47 } },
  address_changed: true, coordinates_origin: "segno", distance_m: 1360, visit_address: null, note: "Il cancello è dietro", proposed_at: "2026-12-14T08:05:00Z", received_at: "2026-12-14T08:05:02Z", state: "in_attesa", resolved_at: null, future_visits: [{ visit_id: VIS, starts_at: "2026-12-21T08:00:00Z" }], ...over,
});

export type Chat = Pick<S["MesConversazione"], "id" | "kind" | "operator_id" | "operator_name" | "can_write" | "operator_here" | "on_shift"> & { messaggi: S["MesMessaggio"][]; letti: number };
export const messaggio = (n: number, body: string, over: Partial<S["MesMessaggio"]> = {}): S["MesMessaggio"] => ({
  id: `ca000000-0000-4000-8000-${String(n).padStart(12, "0")}`, sequence: n, author_side: "operatore", author_name: "Anna Neri", mine: false, body, written_at: "2026-12-14T08:00:00Z", sent_at: "2026-12-14T08:00:02Z", client_message_id: null, urgent: null, attachments: [], ...over,
});
export const COLLEGA = { account_id: "cd000000-0000-4000-8000-000000000002", name: "Collega Prova", me: false };
/** Annuncio `n` della sede; `aperture` sta in `OpzioniHub.apertureDi`. */
export const annuncio = (n: number, over: Partial<S["AnnVoce"]> = {}): S["AnnVoce"] => ({
  id: `cd000000-0000-4000-8000-${String(n).padStart(12, "0")}`, version: 1, title: `Annuncio ${n}`, body: `Testo ${n}`, author_name: "Collega Prova", published_at: "2026-12-14T08:00:00Z", expires_at: null, archived_at: null, expired: false,
  opened_count: 0, not_opened_count: 2, attachments: [], ...over,
});
/** Un file ricevuto. */
export const allegato = (n: number, name = "turni.pdf", media_type = "application/pdf"): S["FilAllegato"] => ({ id: `f1000000-0000-4000-8000-${String(n).padStart(12, "0")}`, name, media_type, size_bytes: 2048, client_file_id: null });
/** Un risultato dell'archivio: un messaggio di Neri Anna. */
export const trovato = (n: number, over: Partial<S["CerVoce"]> = {}): S["CerVoce"] => ({
  id: `ce000000-0000-4000-8000-${String(n).padStart(12, "0")}`, kind: "sede", conversation_id: "cb000000-0000-4000-8000-000000000001", operator_id: OPA, operator_name: "Neri Anna", office_account_id: null, office_name: null, sequence: n, title: null, body: `Risultato ${n}`,
  preview: false, archived_at: null, author_side: "operatore", author_name: "Neri Anna", mine: false, sent_at: "2026-12-14T08:00:00Z", urgent: null, attachments: [], found_in_files: [], ...over,
});
/** Il messaggio urgente `n` di Neri Anna, che nessuno ha ancora preso. */
export const urgenza = (n: number, over: Partial<S["UrgVoce"]> = {}): S["UrgVoce"] => ({
  id: `cc000000-0000-4000-8000-${String(n).padStart(12, "0")}`, state: "in_attesa", version: 1, opened_at: "2026-12-14T08:00:02Z", assigned_name: null, assigned_to_me: false, claimed_at: null, resolved_at: null, outcome: null,
  message_id: `ca000000-0000-4000-8000-${String(n).padStart(12, "0")}`, conversation_id: "cb000000-0000-4000-8000-000000000001", operator_id: OPA, operator_name: "Neri Anna", preview: "La porta è chiusa", written_at: "2026-12-14T08:00:00Z",
  passed_to_me: false, left_without: false, history: [{ kind: "aperta", from_name: null, to_name: null, by_name: null, occurred_at: "2026-12-14T08:00:02Z" }], ...over,
});
export const conversazione = (n: number, messaggi: S["MesMessaggio"][], over: Partial<Chat> = {}): Chat => ({
  id: `cb000000-0000-4000-8000-${String(n).padStart(12, "0")}`, kind: "sede", operator_id: OPA, operator_name: "Neri Anna", can_write: true, operator_here: true, on_shift: true, messaggi, letti: 0, ...over,
});

export interface OpzioniHub {
  visite?: Visita[];
  quadro?: Partial<S["CruQuadro"]>;
  /** Che cosa hanno registrato gli operatori sulla visita aperta. */
  esecuzione?: S["VisEventoEsecuzione"][];
  storia?: S["EventoStoricoPubblico"][];
  /** Campi in piu del dettaglio aperto (recupero, modificabile). */
  dettaglio?: Partial<S["VisDettaglio"]>;
  note?: S["NotNote"];
  /** Ricerche di scenari gia fatte dal server. */
  ricerche?: S["SceRiga"][];
  /** Il giro della visita aperta; senza, un'uscita solo per lei. */
  giro?: Partial<S["VisBlocco"]>;
  ricerca?: S["RicEsito"];
  bozze?: S["BozDettaglio"][];
  viste?: S["VistaSalvata"][];
  altri?: S["PreAltro"][];
  controlli?: S["ConControllo"][];
  /** Avvisi di tutte le sedi: l'array cambia come farebbe il server. */
  avvisi?: S["NotAvviso"][];
  /** Messaggi con gli operatori, dal punto di vista di chi usa l'hub; l'array cambia come farebbe il server. */
  chat?: Chat[];
  /** A chi si può scrivere, e come. */
  chatLimite?: number;
  urgenze?: S["UrgVoce"][];
  urgenzeA?: Partial<Pick<S["UrgElenco"], "people" | "can_manage">>;
  riepilogo?: Partial<S["UrgQuadro"]>;
  chatA?: Partial<Pick<S["MesElenco"], "operators" | "can_write_site" | "can_write_direct" | "can_attach">>;
  /** Risposte dell'archivio, in ordine; finite quelle, vuoto. */
  archivio?: Partial<S["CerPagina"]>[];
  /** Annunci della sede: l'array cambia come farebbe il server. */
  annunci?: S["AnnVoce"][];
  /** Il contenuto di ogni file aperto. */
  contenuto?: BodyInit;
  annunciA?: Partial<Pick<S["AnnElenco"], "can_publish" | "can_see_views" | "can_attach">>;
  apertureDi?: Record<string, S["AnnApertura"][]>;
  /** Mezzi fuori adesso; senza, nessuno. */
  mappa?: S["MapMappa"];
  /** Correzioni di indirizzo: l'array cambia come farebbe il server. */
  proposte?: S["CorProposta"][];
  /** Risposte forzate, consumate in ordine: chiave "METODO /coda". */
  forza?: Record<string, (() => Response | Promise<Response>)[]>;
}

export function creaHub(opz: OpzioniHub = {}) {
  const bozze = opz.bozze ?? [];
  const viste = opz.viste ?? [];
  let disposizione: S["CruDisposizioneUscita"] = { panels: [], version: 0 };
  let io: S["UrgIo"] = { available: true, unavailable: false };
  const chiamate: { metodo: string; coda: string; query: URLSearchParams; corpo?: Record<string, unknown>; ifMatch: string | null }[] = [];
  let n = 0;
  const id = () => `ee000000-0000-4000-8000-${String((n += 1)).padStart(12, "0")}`;
  const TS = "2026-12-14T09:05:00Z";
  const vuota = (): S["NotTesto"] => ({ body: null, revision: 0, editable: true, history: [] });
  const note: S["NotNote"] = opz.note ?? { internal: vuota(), instructions: vuota() };
  const voce = ({ new_request: _a, visit_change: _b, ...v }: S["BozDettaglio"]) => v;

  const caricati = new Map<string, S["FilCaricato"]>();
  const messi = (ids: string[] = []): S["FilAllegato"][] => ids.map((x) => { const f = caricati.get(x)!; return { id: x, name: f.name, media_type: f.media_type, size_bytes: f.size_bytes, client_file_id: x }; });

  /** undefined: la rotta non e dell'hub. */
  async function risposta(r: Request): Promise<Response | undefined> {
    const u = new URL(r.url);
    const m = /\/(?:sites\/[^/]+\/)?(files|announcements|chat|admin-presence|fleet-map|addresses|address-proposals|notifications|conversations|dashboard-preference|dashboard|visits|search|drafts|saved-views|edit-presence|operational-history|planning\/checks|planning\/assignment-notices|planning\/scenario-searches)(\/.*)?$/.exec(u.pathname);
    if (!m) return undefined;
    const coda = `/${m[1]}${m[2] ?? ""}`;
    if (m[1] === "files") {
      const [quale, azione] = (m[2]?.slice(1) ?? "").split("/");
      const cid = quale || u.searchParams.get("client_file_id")!;
      const byte = r.method === "POST" && !quale ? (await r.clone().arrayBuffer()).byteLength : 0;
      chiamate.push({ metodo: r.method, coda, query: u.searchParams, ifMatch: null, ...(byte ? { corpo: { byte, tipo: r.headers.get("content-type"), nome: decodeURIComponent(r.headers.get("x-hcm-file-name")!) } } : {}) });
      const voluta = opz.forza?.[azione === "check" ? "POST /files/check" : `${r.method} ${coda}`]?.shift();
      if (voluta) return voluta();
      if (azione === "content") return new Response(opz.contenuto ?? "%PDF-1.7", { status: 200, headers: { "Content-Type": "application/pdf" } });
      if (!quale) caricati.set(cid, { client_file_id: cid, state: "pronto", name: decodeURIComponent(r.headers.get("x-hcm-file-name")!), media_type: r.headers.get("content-type")!, size_bytes: byte });
      const f = caricati.get(cid);
      return f ? json(200, f) : problema(404, "risorsa_non_disponibile");
    }
    const corpo = ["POST", "PATCH", "PUT"].includes(r.method) ? (JSON.parse((await r.clone().text()) || "{}") as Record<string, unknown>) : undefined;
    const ifMatch = r.headers.get("if-match");
    chiamate.push({ metodo: r.method, coda, query: u.searchParams, ifMatch, ...(corpo ? { corpo } : {}) });
    const forzata = opz.forza?.[`${r.method} ${coda}`]?.shift();
    if (forzata) return forzata();
    if (m[1] === "addresses") return undefined; // solo risposte forzate
    const figlio = m[2]?.slice(1);
    if (m[1] === "admin-presence") {
      if (typeof corpo!["unavailable"] === "boolean") io = { available: !corpo!["unavailable"], unavailable: corpo!["unavailable"] };
      return json(200, io);
    }
    if (m[1] === "announcements") {
      const tutti = (opz.annunci ??= []);
      const PAGINA = 20;
      if (r.method === "GET" && !figlio) {
        const chiusi = u.searchParams.get("state") === "archiviati";
        const visti = tutti.filter((x) => (x.archived_at !== null) === chiusi).sort((a, b) => (b.archived_at ?? b.published_at).localeCompare(a.archived_at ?? a.published_at));
        const da = visti.findIndex((x) => x.id === u.searchParams.get("before")) + 1;
        return json(200, { items: chiusi ? visti.slice(da, da + PAGINA) : visti, has_more: chiusi && visti.length > da + PAGINA, can_publish: true, can_see_views: true, can_attach: true, as_of: TS, ...opz.annunciA } satisfies S["AnnElenco"]);
      }
      if (!figlio) {
        const x = corpo as unknown as S["AnnPubblica"];
        if ((x.last_day as unknown) === "") return problema(422, "dato_non_valido"); // come il server vero
        let a = tutti.find((y) => y.id === x.client_announcement_id);
        if (!a) tutti.push((a = annuncio(0, { id: x.client_announcement_id, title: x.title, body: x.body, author_name: "Utente Prova", published_at: TS, attachments: messi(x.attachments), expires_at: x.last_day ? new Date(Date.parse(`${x.last_day}T23:00:00Z`)).toISOString() : null })));
        return json(200, a);
      }
      const [quale, azione] = figlio.split("/");
      const a = tutti.find((x) => x.id === quale);
      if (!a) return problema(404, "risorsa_non_disponibile");
      if (azione === "views") {
        const items = opz.apertureDi?.[a.id] ?? [];
        return json(200, { announcement_id: a.id, opened_count: items.length, not_opened_count: a.not_opened_count, items, as_of: TS } satisfies S["AnnAperture"]);
      }
      if (a.archived_at || a.version !== corpo!["observed_version"]) return problema(409, "annuncio_gia_archiviato");
      Object.assign(a, { archived_at: TS, version: 2, not_opened_count: null });
      return json(200, a);
    }
    if (m[1] === "chat") {
      const tutte = opz.urgenze ?? [];
      const aperte = tutte.filter((x) => x.state !== "risolta");
      const conta = (f: (x: S["UrgVoce"]) => boolean) => tutte.filter(f).length;
      if (figlio === "search") return json(200, { items: [], next_cursor: null, searches_files: true, pending_files: 0, partial_files: 0, unreadable_files: 0, as_of: TS, ...opz.archivio?.shift() } satisfies S["CerPagina"]);
      if (figlio === "dashboard") return json(200, { waiting_count: conta((x) => x.state === "in_attesa"), in_charge_count: conta((x) => x.state === "in_carico"), mine_count: conta((x) => x.state === "in_carico" && x.assigned_to_me), resolved_count: conta((x) => x.state === "risolta"), unread_count: 0, unread_conversations: 0, conversations: [], as_of: TS, ...opz.riepilogo } satisfies S["UrgQuadro"]);
      if (r.method === "GET") return json(200, { items: u.searchParams.get("state") === "risolte" ? tutte.filter((x) => x.state === "risolta") : aperte, truncated: false, waiting_count: conta((x) => x.state === "in_attesa"), mine_count: conta((x) => x.state === "in_carico" && x.assigned_to_me), people: [{ account_id: "cd000000-0000-4000-8000-000000000001", name: "Utente Prova", me: true }, COLLEGA], can_manage: true, me: io, as_of: TS, ...opz.urgenzeA } satisfies S["UrgElenco"]);
      const [, quale, azione] = figlio!.split("/");
      const x = tutte.find((y) => y.id === quale);
      if (!x) return problema(404, "urgenza_non_disponibile");
      if (x.state === "risolta") return problema(409, "urgenza_gia_risolta");
      if (azione === "claim" && x.state !== "in_attesa") return problema(409, "urgenza_gia_presa");
      if (x.version !== corpo!["version"]) return problema(409, "urgenza_cambiata");
      const a = azione === "reassign" && corpo!["to_account_id"] === COLLEGA.account_id;
      const passo = (kind: S["UrgPassaggio"]["kind"]): S["UrgPassaggio"] => ({ kind, from_name: x.assigned_name, to_name: a ? COLLEGA.name : "Utente Prova", by_name: "Utente Prova", occurred_at: TS });
      if (azione === "resolve") Object.assign(x, { state: "risolta", resolved_at: TS, outcome: corpo!["outcome"], history: [...x.history, passo("risolta")] });
      else Object.assign(x, { state: "in_carico", claimed_at: TS, assigned_name: a ? COLLEGA.name : "Utente Prova", assigned_to_me: !a, passed_to_me: false, history: [...x.history, passo(azione === "claim" ? "presa" : x.assigned_name ? "passata" : "assegnata")] });
      x.version += 1;
      return json(200, x);
    }
    if (m[1] === "fleet-map") return json(200, opz.mappa ?? mappa({ vehicles: [] }));
    if (m[1] === "address-proposals") {
      const tutte = opz.proposte ?? [];
      if (r.method === "GET") return json(200, { items: tutte.filter((x) => x.state === (u.searchParams.get("state") ?? "in_attesa")), open_count: tutte.filter((x) => x.state === "in_attesa").length, as_of: TS } satisfies S["CorProposte"]);
      const [quale, azione] = figlio!.split("/");
      const p = tutte.find((x) => x.id === quale);
      if (!p) return problema(404, "risorsa_non_disponibile");
      if (p.state !== "in_attesa") return problema(409, "proposta_gia_decisa");
      if (azione === "approve") {
        if (ifMatch !== `"${p.patient_version}"`) return problema(412, "versione_diversa");
        const punto = corpo!["coordinates"] as S["Coordinate"] | undefined;
        if (!punto && !p.proposed.coordinates) return problema(422, "coordinate_mancanti");
        if (punto) p.proposed = { ...p.proposed, coordinates: punto };
        p.current = p.proposed;
      }
      p.state = azione === "approve" ? "approvata" : "rifiutata";
      p.resolved_at = TS;
      return json(200, p);
    }
    if (m[1] === "notifications") {
      const tutti = opz.avvisi ?? [];
      const q = u.searchParams;
      if (r.method === "GET") {
        const aperti = tutti.filter((x) => x.state === "aperto");
        const items = tutti.filter((x) => x.state === (q.get("state") ?? "aperto") && (!q.get("origin") || x.site_id === q.get("origin")) && (!q.get("severity") || x.severity === q.get("severity")) && (!q.get("category") || x.category === q.get("category")) && (q.get("unread") !== "true" || !x.read) && (!q.get("visit") || x.visits.some((v) => v.visit_id === q.get("visit"))));
        const sedi = [...new Map(tutti.map((x) => [x.site_id, x.site_name]))].map(([site_id, site_name]) => ({ site_id, site_name, open_count: aperti.filter((x) => x.site_id === site_id).length, unread_count: aperti.filter((x) => x.site_id === site_id && !x.read).length }));
        return json(200, { items, truncated: false, open_count: aperti.length, unread_count: aperti.filter((x) => !x.read).length, urgent_count: aperti.filter((x) => x.severity === "urgente").length, sites: sedi, as_of: TS } satisfies S["NotCentro"]);
      }
      const [quale, azione] = figlio!.split("/");
      const a = tutti.find((x) => x.id === quale);
      if (!a) return problema(404, "avviso_non_disponibile");
      if (azione === "read") { a.read = a.last_at <= (corpo!["last_at"] as string); return new Response(null, { status: 204 }); }
      if (a.state !== "aperto") return problema(409, "avviso_gia_risolto");
      a.state = "risolto";
      a.can_resolve = false;
      a.resolved_at = TS;
      return json(200, a);
    }
    if (m[1] === "conversations") {
      const tutte = opz.chat ?? [];
      const PAGINA = 50;
      if (!figlio) {
        const items = tutte.filter((c) => c.messaggi.length).map(({ messaggi, letti, ...c }) => {
          const x = messaggi.at(-1)!;
          return { ...c, last_sequence: x.sequence, unread_count: messaggi.filter((y) => y.sequence > letti && y.author_side === "operatore").length, last_message: { author_side: x.author_side, author_name: x.author_name, preview: x.body.slice(0, 120), sent_at: x.sent_at, attachment_count: x.attachments.length } };
        }).sort((a, b) => b.last_message.sent_at.localeCompare(a.last_message.sent_at));
        const solo = u.searchParams.get("operator");
        const visti = items.filter((c) => !solo || c.operator_id === solo);
        const limite = opz.chatLimite ?? 200;
        return json(200, { items: visti.slice(0, limite), truncated: visti.length > limite, unread_count: items.reduce((t, c) => t + c.unread_count, 0), operators: [{ operator_id: OPA, operator_name: "Neri Anna", reads_site: true, reads_direct: true, operator_here: true, on_shift: true }], can_write_site: true, can_write_direct: true, can_attach: true, as_of: TS, ...opz.chatA } satisfies S["MesElenco"]);
      }
      if (figlio === "messages") {
        const x = corpo as unknown as S["MesInvia"];
        let c = tutte.find((y) => y.kind === x.kind && y.operator_id === x.operator_id);
        if (c && !c.can_write) return problema(409, "destinatario_non_attivo");
        if (!c) tutte.push((c = conversazione(90 + tutte.length, [], { kind: x.kind, operator_id: x.operator_id, operator_name: opz.chatA?.operators?.find((o) => o.operator_id === x.operator_id)?.operator_name ?? "Neri Anna" })));
        let nuovo = c.messaggi.find((y) => y.client_message_id === x.client_message_id);
        if (nuovo && nuovo.body !== x.body) return problema(409, "evento_duplicato");
        if (!nuovo) c.messaggi.push((nuovo = messaggio((c.messaggi.at(-1)?.sequence ?? 0) + 1, x.body, { id: id(), author_side: "ufficio", author_name: "Utente Prova", mine: true, written_at: TS, sent_at: TS, client_message_id: x.client_message_id, attachments: messi(x.attachments) })));
        return json(200, { conversation_id: c.id, message: nuovo } satisfies S["MesInviato"]);
      }
      const [quale, azione] = figlio.split("/");
      const c = tutte.find((x) => x.id === quale);
      if (!c) return problema(404, "risorsa_non_disponibile");
      if (azione === "read-cursor") { c.letti = Math.max(c.letti, corpo!["last_seen_sequence"] as number); return new Response(null, { status: 204 }); }
      const prima = Number(u.searchParams.get("before") ?? Infinity);
      const visti = c.messaggi.filter((x) => x.sequence < prima);
      return json(200, { items: visti.slice(-PAGINA), has_more: visti.length > PAGINA } satisfies S["MesPagina"]);
    }
    if (m[1] === "planning/checks") return json(200, { items: opz.controlli ?? [] });
    if (m[1] === "planning/scenario-searches") {
      if (figlio) return json(200, { id: figlio, source: "ritardo", reference_at: TS, result_class: "INFEASIBLE_PROVEN", diagnostic_codes: [], affected: [], scenarios: [] } satisfies S["SceRicerca"]);
      return r.method === "GET" ? json(200, { items: (opz.ricerche ?? []).filter((x) => x.affected_visit_ids.includes(u.searchParams.get("visit_id") ?? "")) }) : undefined;
    }
    if (m[1] === "dashboard") return json(200, { day: "2026-12-14", as_of: "2026-12-14T09:00:00Z", alerts_total: 0, alerts: [], visits: { total: 0, not_feasible: 0, to_check: 0, completed: 0, in_progress: 0, ready: 0, not_done: [], not_done_total: 0 }, to_schedule: { total: 0, urgent: 0, items: [] }, operators: [], vehicles: [], phone_records_to_check: 0, to_inform: [], ...opz.quadro });
    if (m[1] === "dashboard-preference") {
      if (r.method === "GET") return json(200, disposizione);
      if (ifMatch !== `"${disposizione.version}"`) return problema(412, "versione_superata");
      disposizione = { panels: corpo!["panels"] as S["CruRiquadro"][], version: disposizione.version + 1 };
      return json(200, disposizione);
    }
    if (m[1] === "visits") {
      const tutte = opz.visite ?? [];
      if (!figlio) return json(200, { items: tutte, next_cursor: null, as_of: "2026-12-14T09:00:00Z" });
      if (figlio.endsWith("/history")) return json(200, { items: opz.storia ?? [], next_cursor: null, labels: { [IO]: "Utente Prova", [VEA]: "MEZZO-1", [VEB]: "MEZZO-2", [VIS]: "Rosa Bianchi" } });
      if (figlio.endsWith("/recovery")) return !opz.dettaglio?.recoverable ? problema(409, "visita_non_recuperabile") : json(200, { request_id: RIC, occurrence_id: id(), created: true });
      if (figlio.endsWith("/notes")) {
        if (r.method === "GET") return json(200, note);
        const { kind, body, observed_revision: letta } = corpo as unknown as S["NotModifica"];
        const campo = kind === "interna" ? "internal" : "instructions";
        const ora = note[campo]!;
        if (letta !== ora.revision) return problema(409, "nota_cambiata");
        note[campo] = { ...ora, body, revision: letta + 1, history: [{ revision: letta + 1, body, author_name: "Utente Prova", created_at: TS }, ...ora.history] };
        return json(200, note);
      }
      const v = tutte.find((x) => x.id === figlio);
      if (!v) return problema(404, "visita_non_disponibile");
      return json(200, {
        ...v, agreement_revision_no: 1, confirmed_at: TS, service_revision_id: id(), cancellation: null, revisions: [], execution_events: opz.esecuzione ?? [], verification: { channel: "telefono", outcome: "accettato", declared_at: TS, verified_by: IO },
        address: { street: "Via Prova", civic: "1", city: "Roma", postal_code: null, access_notes: null, contact_name: null, contact_phone: null, floor: null, intercom: null, lift: null, parking: null },
        changeable: v.confirmation_state === "confermata" && !(opz.esecuzione ?? []).length, cancellable: v.confirmation_state === "confermata" && !(opz.esecuzione ?? []).length, recoverable: false, recovery: null, recovers_visit_id: null, execution_changes: [], deliveries: [], handovers: [], previous_registration: null, ...opz.dettaglio,
        assignments: v.operator_ids.map((o, i) => ({ occurrence_role_slot_id: POSTO, operator_id: o, member_role: i ? "passeggero" : "conducente" })),
        route_block: { vehicle_id: VEA, planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T08:50:00Z", return_travel_min: 15, return_buffer_min: 5, stops: [{ visit_id: v.id, travel_min: 15, buffer_min: 5, arrival: v.agreed_start, start: v.agreed_start, end: "2026-12-21T08:30:00Z" }], ...opz.giro },
      });
    }
    if (m[1] === "search") return json(200, opz.ricerca ?? { patients: { items: [], has_more: false }, visits: { items: [], has_more: false }, operators: { items: [], has_more: false }, vehicles: { items: [], has_more: false } });
    if (m[1] === "edit-presence") return json(200, { others: corpo!["action"] === "apri" ? (opz.altri ?? []) : [], expires_in_s: 90 });
    if (m[1] === "operational-history") return json(200, { items: opz.storia ?? [], next_cursor: null, labels: { [IO]: "Utente Prova", [VIS]: "Rosa Bianchi", ...NOMI.veicoli } });
    if (m[1] === "drafts") {
      if (!figlio && r.method === "GET") {
        const di = u.searchParams.get("visit_id");
        return json(200, { items: bozze.filter((b) => !di || b.visit_id === di).map(voce) });
      }
      if (r.method === "POST") {
        const nv = (corpo!["visit_id"] as string | undefined) ?? null;
        if (nv && bozze.some((b) => b.visit_id === nv)) return problema(409, "bozza_gia_presente");
        const b = { id: id(), kind: nv ? "modifica_visita" : "nuova_richiesta", visit_id: nv, request_id: null, base_version: (corpo!["base_version"] as number) ?? null, patient_name: null, agreed_start: null, stale: false, created_at: TS, updated_at: TS, version: 1, new_request: corpo!["new_request"] ?? null, visit_change: corpo!["visit_change"] ?? null } as S["BozDettaglio"];
        bozze.push(b);
        return json(201, b);
      }
      const i = bozze.findIndex((b) => b.id === figlio);
      if (i < 0) return problema(404, "bozza_non_disponibile");
      if (r.method === "GET") return json(200, bozze[i]);
      if (r.method === "DELETE") { bozze.splice(i, 1); return new Response(null, { status: 204 }); }
      if (ifMatch !== `"${bozze[i]!.version}"`) return problema(412, "versione_superata");
      bozze[i] = { ...bozze[i]!, ...corpo, version: bozze[i]!.version + 1 } as S["BozDettaglio"];
      return json(200, bozze[i]);
    }
    if (!figlio && r.method === "GET") return json(200, { items: viste });
    if (r.method === "POST") {
      if (viste.some((v) => v.label === corpo!["label"])) return problema(409, "vista_nome_usato");
      const v = { ...corpo, id: id(), version: 1 } as unknown as S["VistaSalvata"];
      viste.push(v);
      return json(201, v);
    }
    const i = viste.findIndex((v) => v.id === figlio);
    if (i < 0) return problema(404, "vista_non_disponibile");
    if (r.method === "DELETE") { viste.splice(i, 1); return new Response(null, { status: 204 }); }
    if (ifMatch !== `"${viste[i]!.version}"`) return problema(412, "versione_superata");
    viste[i] = { ...viste[i]!, ...corpo, version: viste[i]!.version + 1 } as S["VistaSalvata"];
    return json(200, viste[i]);
  }
  return { risposta, chiamate, note, bozze, viste, disposizione: () => disposizione };
}
