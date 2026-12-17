// Server finto dei trasferimenti tra sedi (W-STA-002): risponde come il contratto OpenAPI (If-Match = version, 412/428,
// 409 `periodo_sovrapposto`/`transizione_non_valida`/`richiesta_scaduta`, 422 `operatore_non_idoneo`, 403, 404 uniforme
// `risorsa_non_disponibile`) e registra le chiamate. Avvolge il server finto degli operatori (anagrafica, cataloghi).
// Orologio fisso: 2026-12-12T09:30:00Z. Dati sintetici, nessuna rete.
import { vi } from "vitest";
import { json, problema, sedeA, sedeB, TENANT } from "./servitore";
import { creaServitoreOperatori, Q, type OpzioniOperatori } from "./servitoreOperatori";

export const ADESSO = "2026-12-12T09:30:00Z";
export const sedeC = { id: "cccccccc-0000-4000-8000-00000000000c", code: "SC", name: "Sede Gamma", timezone: "Europe/Rome" };
export const OP1 = "d0000000-0000-4000-8000-000000000001"; // Bianchi Giulia, sede A, attiva, INF e OSS
export const OP2 = "d0000000-0000-4000-8000-000000000002"; // Neri Marco, sede A, non attivo
export const OP_OSPITE = "e0000000-0000-4000-8000-000000000001"; // Conti Luca, sede B, ricevuto dalla sede A
export const CAND1 = "b0000000-0000-4000-8000-000000000001"; // candidato della sede B
export const CAND2 = "b0000000-0000-4000-8000-000000000002";

type Stato = "in_attesa" | "accettata" | "rifiutata" | "ritirata" | "scaduta";
export interface Rich {
  id: string; origin_site_id: string; destination_site_id: string; operator_id: string | null; qualification_id: string | null;
  starts_at: string; ends_at: string; state: Stato; requested_at: string; requested_by: string; decided_at: string | null; decided_by: string | null;
  assignment_id: string | null; version: number;
}
export interface Ass {
  id: string; operator_id: string; origin_site_id: string; destination_site_id: string; starts_at: string; ends_at: string; state: "programmata" | "in_corso" | "conclusa" | "annullata";
  ended_early: boolean; ended_early_at: string | null; cancelled_at: string | null; request_id: string | null; approved_at: string; approved_by: string; version: number;
}

export interface OpzioniTrasferimenti extends OpzioniOperatori {
  /** Assegnazioni iniziali (di OP1 o dell'ospite). */
  assegnazioni?: Ass[];
  richieste?: Rich[];
  /** Nessuna richiesta o assegnazione. */
  vuoto?: boolean;
  /** Il trasferimento diretto da 403 (non si gestiscono entrambe le sedi). */
  negaDiretto?: boolean;
  /** Il `GET site-assignments` risponde cosi (es. 404 dopo la fine del trasferimento). */
  forzaAsync?: Record<string, (url: URL) => Response | Promise<Response>>;
}

const UTENTE = "22222222-2222-4222-8222-222222222222";
const T = (iso: string) => new Date(iso).getTime();

export const ass = (id: string, da: string, a: string, extra: Partial<Ass> = {}): Ass => ({
  id, operator_id: OP1, origin_site_id: sedeA.id, destination_site_id: sedeB.id, starts_at: da, ends_at: a,
  state: T(da) > T(ADESSO) ? "programmata" : T(a) <= T(ADESSO) ? "conclusa" : "in_corso", ended_early: false, ended_early_at: null, cancelled_at: null,
  request_id: null, approved_at: "2026-12-10T09:00:00Z", approved_by: UTENTE, version: 1, ...extra,
});
export const rich = (id: string, sedeOrigine: string, sedeDestinazione: string, extra: Partial<Rich> = {}): Rich => ({
  id, origin_site_id: sedeOrigine, destination_site_id: sedeDestinazione, operator_id: null, qualification_id: null,
  starts_at: "2026-12-20T07:00:00Z", ends_at: "2026-12-27T17:00:00Z", state: "in_attesa", requested_at: "2026-12-11T10:00:00Z", requested_by: UTENTE,
  decided_at: null, decided_by: null, assignment_id: null, version: 1, ...extra,
});

export function creaServitoreTrasferimenti(opz: OpzioniTrasferimenti = {}) {
  const base = creaServitoreOperatori(opz);
  const radice = `/api/v1/tenants/${TENANT}`;
  const s = `${radice}/sites/${sedeA.id}`;
  const assegnazioni: Ass[] = opz.vuoto ? [] : (opz.assegnazioni ?? []).map((a) => ({ ...a }));
  const richieste: Rich[] = opz.vuoto ? [] : (opz.richieste ?? []).map((r) => ({ ...r }));
  const candidati = [
    { id: CAND1, code: "B-001", first_name: "Sara", last_name: "Rossi", qualifications: [{ qualification_id: Q.inf, code: "INF", label: "Infermiere" }] },
    { id: CAND2, code: "B-002", first_name: "Piero", last_name: "Gialli", qualifications: [] },
  ];
  const ospite = { id: OP_OSPITE, code: "B-100", first_name: "Luca", last_name: "Conti", main_site_id: sedeB.id, effective_site_id: sedeA.id, status: "attivo", status_reason_code: null, driving_eligible: false, account_id: null, equipment: [], missing_equipment: [], qualifications: [{ qualification_id: Q.oss, code: "OSS", label: "Operatore socio-sanitario", valid_from: "2026-12-01" }], transfer: "in", version: 4 };
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown>; query: string }[] = [];
  const scadute = new Set<string>();
  let n = 0;

  const versione = (r: Request) => { const h = r.headers.get("if-match"); return h === null ? ("manca" as const) : Number(h.replace(/"/g, "")); };
  const campo422 = (field: string, code: string) => json(422, { type: "about:blank", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field, code }] });
  const stato = (a: Ass): Ass["state"] => (a.cancelled_at ? "annullata" : T(a.starts_at) > T(ADESSO) ? "programmata" : T(a.ends_at) <= T(ADESSO) ? "conclusa" : "in_corso");

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const percorso = url.pathname;
    const corpo = ["POST", "PATCH", "PUT"].includes(r.method) ? ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), query: url.search, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    const forzata = opz.forzaAsync?.[chiave];
    if (forzata) return forzata(url);

    if (chiave === `GET ${radice}/sites`) return json(200, { items: [sedeA, sedeB, sedeC] });
    // Elenco operatori della sede e dettaglio dell'ospite: campi della sede effettiva e del trasferimento.
    if (chiave === `GET ${s}/operators`) {
      if (opz.senzaPermesso) return problema(403, "permesso_negato");
      const q = url.searchParams;
      const propri = base.operatori.filter((o) => !q.get("status") || o.status === q.get("status")).map((o) => ({ ...o, missing_equipment: [], effective_site_id: o.main_site_id, transfer: "none" }));
      return json(200, { items: opz.vuoto ? [] : [...propri, ...(q.get("status") === "non_attivo" ? [] : [ospite])], next_cursor: null, as_of: ADESSO });
    }
    if (chiave === `GET ${s}/operators/${OP_OSPITE}`) return json(200, { ...ospite, events: [] });
    const dettaglio = new RegExp(`^${s}/operators/(${OP1}|${OP2})$`).exec(percorso);
    if (dettaglio && r.method === "GET") {
      const resp = await base.fetchFinto(input, init);
      const dati = (await resp.clone().json()) as Record<string, unknown>;
      const fuori = assegnazioni.find((a) => a.operator_id === dettaglio[1] && stato(a) === "in_corso");
      return json(resp.status, resp.ok ? { ...dati, effective_site_id: fuori?.destination_site_id ?? sedeA.id, transfer: fuori ? "out" : "none" } : dati);
    }

    // Assegnazioni dell'operatore
    const mAss = new RegExp(`^${s}/operators/([^/]+)/site-assignments(/([^/]+)/end)?$`).exec(percorso);
    if (mAss) {
      const op = mAss[1]!;
      if (r.method === "GET") {
        if (op !== OP1 && op !== OP2 && op !== OP_OSPITE) return problema(404, "risorsa_non_disponibile");
        return json(200, { items: assegnazioni.filter((a) => a.operator_id === op).map((a) => ({ ...a, state: stato(a) })), as_of: ADESSO });
      }
      if (r.method === "POST" && !mAss[2]) {
        if (opz.negaDiretto) return problema(403, "permesso_negato");
        const c = corpo as { destination_site_id: string; starts_at: string; ends_at: string };
        if (op === OP2) return campo422("operator_id", "operatore_non_idoneo");
        if (T(c.ends_at) <= T(c.starts_at) || T(c.ends_at) <= T(ADESSO)) return campo422("ends_at", "periodo_non_valido");
        if (c.destination_site_id === sedeA.id) return campo422("destination_site_id", "sede_non_valida");
        if (assegnazioni.some((a) => a.operator_id === op && !a.cancelled_at && T(a.starts_at) < T(c.ends_at) && T(c.starts_at) < T(a.ends_at))) return problema(409, "periodo_sovrapposto");
        n += 1;
        const nuova = ass(`f0000000-0000-4000-8000-0000000000${n}0`, T(c.starts_at) < T(ADESSO) ? ADESSO : new Date(c.starts_at).toISOString(), new Date(c.ends_at).toISOString(), { operator_id: op, destination_site_id: c.destination_site_id });
        assegnazioni.push(nuova);
        return json(201, nuova);
      }
      if (r.method === "POST" && mAss[2]) {
        const a = assegnazioni.find((x) => x.id === mAss[3]);
        if (!a) return problema(404, "risorsa_non_disponibile");
        const v = versione(r);
        if (v === "manca") return problema(428, "if_match_mancante");
        if (v !== a.version) return problema(412, "versione_diversa");
        const st = stato(a);
        if (st === "programmata") a.cancelled_at = ADESSO;
        else if (st === "in_corso") { a.ends_at = ADESSO; a.ended_early = true; a.ended_early_at = ADESSO; }
        else return problema(409, "transizione_non_valida");
        a.version += 1;
        return json(200, { ...a, state: stato(a) });
      }
    }

    // Candidati
    if (chiave === `GET ${s}/transfer-candidates`) {
      const o = url.searchParams.get("origin_site_id");
      if (o === sedeA.id) return campo422("origin_site_id", "sede_non_valida");
      if (o !== sedeB.id) return problema(404, "risorsa_non_disponibile");
      return json(200, { items: candidati, next_cursor: null, as_of: ADESSO });
    }

    // Richieste
    if (chiave === `GET ${s}/transfer-requests`) {
      if (opz.senzaPermesso) return problema(403, "permesso_negato");
      const q = url.searchParams;
      const dir = q.get("direction");
      const lista = richieste
        .filter((x) => (dir === "out" ? x.destination_site_id === sedeA.id : x.origin_site_id === sedeA.id) && (!q.get("state") || x.state === q.get("state")))
        .map((x) => (scadute.has(x.id) ? { ...x, state: "scaduta" as const } : x));
      return json(200, { items: lista, next_cursor: null, as_of: ADESSO });
    }
    if (chiave === `POST ${s}/transfer-requests`) {
      const c = corpo as { origin_site_id: string; operator_id?: string | null; qualification_id?: string | null; starts_at: string; ends_at: string };
      if (c.origin_site_id === sedeA.id) return campo422("origin_site_id", "sede_non_valida");
      if (c.operator_id && c.qualification_id) return campo422("operator_id", "operatore_non_idoneo");
      if (c.operator_id && c.operator_id !== CAND1 && c.operator_id !== CAND2) return problema(404, "risorsa_non_disponibile");
      if (T(c.ends_at) <= T(c.starts_at)) return campo422("ends_at", "periodo_non_valido");
      if (c.operator_id === CAND2) return problema(409, "periodo_sovrapposto");
      n += 1;
      const nuova = rich(`a1000000-0000-4000-8000-0000000000${n}0`, c.origin_site_id, sedeA.id, { operator_id: c.operator_id ?? null, qualification_id: c.qualification_id ?? null, starts_at: new Date(c.starts_at).toISOString(), ends_at: new Date(c.ends_at).toISOString() });
      richieste.push(nuova);
      return json(201, nuova);
    }
    const mRic = new RegExp(`^${s}/transfer-requests/([^/]+)/(accept|reject|withdraw)$`).exec(percorso);
    if (mRic && r.method === "POST") {
      const x = richieste.find((y) => y.id === mRic[1]);
      if (!x) return problema(404, "risorsa_non_disponibile");
      const v = versione(r);
      if (v === "manca") return problema(428, "if_match_mancante");
      if (v !== x.version) return problema(412, "versione_diversa");
      if (x.state !== "in_attesa") return problema(409, "transizione_non_valida");
      if (scadute.has(x.id)) return problema(409, "richiesta_scaduta");
      if (mRic[2] === "accept") {
        const c = corpo as { operator_id?: string | null } | undefined;
        if (x.operator_id && c?.operator_id) return campo422("operator_id", "operatore_non_idoneo");
        const persona = x.operator_id ?? c?.operator_id;
        if (!persona || persona === OP2) return campo422("operator_id", "operatore_non_idoneo");
        n += 1;
        const nuova = ass(`f0000000-0000-4000-8000-0000000001${n}0`, x.starts_at, x.ends_at, { operator_id: persona, destination_site_id: x.destination_site_id, request_id: x.id });
        assegnazioni.push(nuova);
        x.state = "accettata"; x.assignment_id = nuova.id;
        x.version += 1;
        return json(200, { assignment: nuova, request: x });
      }
      x.state = mRic[2] === "reject" ? "rifiutata" : "ritirata";
      x.version += 1;
      return json(200, x);
    }
    return base.fetchFinto(input, init);
  });

  return { fetchFinto, chiamate, base, assegnazioni, richieste, scadute, conteggio: (metodo: string, percorso: string) => chiamate.filter((c) => c.metodo === metodo && c.percorso === percorso).length };
}
