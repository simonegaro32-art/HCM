// Server finto degli operatori (W-STA-001): risponde come il contratto OpenAPI (If-Match = version, 412/428, 409, 422,
// 403, 404) e registra le chiamate. Dati sintetici, nessuna rete.
import { vi } from "vitest";
import { json, problema, sedeA, sedeB, TENANT } from "./servitore";

export const Q = { inf: "a0000000-0000-4000-8000-000000000001", oss: "a0000000-0000-4000-8000-000000000002", adi: "a0000000-0000-4000-8000-000000000003" };
export const SERVIZIO = "c0000000-0000-4000-8000-000000000001";
export const ACC_LIBERO = "44444444-0000-4000-8000-000000000001";
const T0 = "2026-12-01T09:00:00Z";
const QUALIFICHE = [
  { id: Q.inf, code: "INF", label: "Infermiere", active: true, version: 1, used_by: [] },
  { id: Q.oss, code: "OSS", label: "Operatore socio-sanitario", active: true, version: 1, used_by: [] },
  { id: Q.adi, code: "ADI", label: "Assistente domiciliare", active: false, version: 2, used_by: [] },
];

export const D = { zaino: "e0000000-0000-4000-8000-000000000001", ossimetro: "e0000000-0000-4000-8000-000000000002", vecchio: "e0000000-0000-4000-8000-000000000003" };
const DOTAZIONI = [
  { id: D.zaino, code: "ZAINO", label: "Zaino medicazioni", active: true, version: 1, used_by: [] },
  { id: D.ossimetro, code: "OSSI", label: "Ossimetro", active: true, version: 1, used_by: [] },
  { id: D.vecchio, code: "VECCHIO", label: "Tablet vecchio", active: false, version: 2, used_by: [] },
];
/** La prestazione SERVIZIO richiede questi tipi (DEC-76): chi non li ha riceve la segnalazione, non l'esclusione. */
const RICHIESTE = [D.zaino, D.vecchio];

type Dot = { equipment_type_id: string; code: string; label: string; valid_from: string };
type Ass = { qualification_id: string; code: string; label: string; valid_from: string };
interface Op {
  id: string; code: string; first_name: string; last_name: string; main_site_id: string; status: "attivo" | "non_attivo";
  status_reason_code: string | null; driving_eligible: boolean; account_id: string | null; qualifications: Ass[]; equipment: Dot[]; version: number;
}
const ass = (id: string): Ass => {
  const q = QUALIFICHE.find((x) => x.id === id)!;
  return { qualification_id: q.id, code: q.code, label: q.label, valid_from: "2026-12-01" };
};

const dot = (id: string): Dot => {
  const t = DOTAZIONI.find((x) => x.id === id)!;
  return { equipment_type_id: t.id, code: t.code, label: t.label, valid_from: "2026-12-01" };
};

export interface OpzioniOperatori {
  vuoto?: boolean;
  /** 403 sull'elenco: permesso mancante sulla sede. */
  senzaPermesso?: boolean;
  /** Risposte forzate per una chiave «METODO percorso». */
  forza?: Record<string, () => Response>;
}

export function creaServitoreOperatori(opz: OpzioniOperatori = {}) {
  const radice = `/api/v1/tenants/${TENANT}`;
  const base = `${radice}/sites/${sedeA.id}/operators`;
  const operatori: Op[] = opz.vuoto ? [] : [
    { id: "d0000000-0000-4000-8000-000000000001", code: "OP-001", first_name: "Giulia", last_name: "Bianchi", main_site_id: sedeA.id, status: "attivo", status_reason_code: null, driving_eligible: true, account_id: null, qualifications: [ass(Q.inf), ass(Q.oss)], equipment: [dot(D.zaino)], version: 3 },
    { id: "d0000000-0000-4000-8000-000000000002", code: "OP-002", first_name: "Marco", last_name: "Neri", main_site_id: sedeA.id, status: "non_attivo", status_reason_code: "cessazione_rapporto", driving_eligible: false, account_id: "44444444-0000-4000-8000-0000000000aa", qualifications: [ass(Q.oss)], equipment: [], version: 5 },
  ];
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown>; query: string }[] = [];
  const stato = { versioneCambiata: false };
  const eventi = new Map<string, unknown[]>();
  const sforamenti = new Map<string, Record<string, unknown>[]>();
  const mancanti = (o: Op) => RICHIESTE.filter((id) => !o.equipment.some((x) => x.equipment_type_id === id)).map((id) => {
    const t = DOTAZIONI.find((x) => x.id === id)!;
    return { equipment_type_id: t.id, code: t.code, label: t.label, type_active: t.active };
  });
  // Sempre `equipment`; `missing_equipment` e sempre presente (vuoto senza prestazione), come nel contratto.
  const pubblico = (o: Op, conServizio = false) => ({ ...o, missing_equipment: conServizio ? mancanti(o) : [] });
  const dettaglio = (o: Op) => ({ ...o, missing_equipment: [], events: eventi.get(o.id) ?? [{ action: "creato", actor_account_id: "22222222-2222-4222-8222-222222222222", created_at: T0, status_after: "attivo", driving_eligible_after: true, added_qualification_ids: [], removed_qualification_ids: [], reason_code: null, linked_account_id: null }] });
  const campo422 = (field: string, code: string) => json(422, { type: "about:blank", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field, code }] });
  const versione = (r: Request) => { const h = r.headers.get("if-match"); return h === null ? ("manca" as const) : Number(h.replace(/"/g, "")); };
  let n = 0;

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const percorso = url.pathname;
    const corpo = ["POST", "PATCH", "PUT"].includes(r.method) ? ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), query: url.search, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    const forzata = opz.forza?.[chiave];
    if (forzata) return forzata();

    if (chiave === `GET ${radice}/qualifications`) return json(200, { items: QUALIFICHE });
    if (chiave === `GET ${radice}/equipment-types`) return json(200, { items: DOTAZIONI });
    if (chiave === `GET ${radice}/services`) {
      return json(200, { items: [{ id: SERVIZIO, code: "MED", name: "Medicazione", active: true, version: 1, current_revision: null }] });
    }
    if (chiave === `GET ${radice}/accounts`) {
      const a = (id: string, username: string, nome: string, sedi: string[], role = "operatore") => ({ id, username, display_name: nome, role_code: role, status: "attivo", site_ids: sedi, version: 1, created_at: T0, updated_at: T0 });
      return json(200, { items: [a(ACC_LIBERO, "paola.rossi", "Paola Rossi", [sedeA.id]), a("44444444-0000-4000-8000-000000000002", "due.sedi", "Due Sedi", [sedeA.id, "bbbbbbbb-0000-4000-8000-00000000000b"]), a("44444444-0000-4000-8000-000000000003", "anna.amm", "Anna Amm", [sedeA.id], "amministrativo")], next_cursor: null, as_of: T0 });
    }
    if (chiave === `GET ${radice}/accounts/44444444-0000-4000-8000-0000000000aa`) {
      return json(200, { id: "44444444-0000-4000-8000-0000000000aa", username: "marco.neri", display_name: "Marco Neri", role_code: "operatore", status: "sospeso", site_ids: [sedeA.id], version: 2, created_at: T0, updated_at: T0 });
    }
    if (chiave === `GET ${radice}/sites`) return json(200, { items: [sedeA, sedeB] });
    if (!percorso.startsWith(base)) return problema(404, "non_trovato");
    // Trasferimenti (W-STA-002): qui nessun periodo; le prove dedicate usano servitoreTrasferimenti.
    if (r.method === "GET" && /\/operators\/[^/]+\/site-assignments$/.test(percorso)) return json(200, { items: [], as_of: "2026-12-12T09:30:00Z" });

    if (chiave === `GET ${base}`) {
      if (opz.senzaPermesso) return problema(403, "permesso_negato");
      const q = url.searchParams;
      let lista = operatori.filter((o) => (!q.get("status") || o.status === q.get("status")) && (!q.get("qualification_id") || o.qualifications.some((x) => x.qualification_id === q.get("qualification_id"))));
      if (q.get("service_id")) {
        if (q.get("service_id") !== SERVIZIO) return problema(404, "prestazione_non_disponibile");
        lista = lista.filter((o) => o.status === "attivo" && o.qualifications.some((x) => x.qualification_id === Q.inf));
      }
      return json(200, { items: lista.map((o) => pubblico(o, Boolean(q.get("service_id")))), next_cursor: null, as_of: "2026-12-12T09:30:00Z" });
    }
    if (chiave === `POST ${base}`) {
      const c = corpo as { code: string; first_name: string; last_name: string; driving_eligible?: boolean; new_account?: { username: string; display_name?: string } };
      if (operatori.some((o) => o.code.toLowerCase() === c.code.toLowerCase())) return problema(409, "codice_operatore_esistente");
      n += 1;
      const nuovo: Op = { id: `d0000000-0000-4000-8000-0000000001${n}0`, code: c.code, first_name: c.first_name, last_name: c.last_name, main_site_id: sedeA.id, status: "attivo", status_reason_code: null, driving_eligible: c.driving_eligible ?? true, account_id: c.new_account ? "44444444-0000-4000-8000-0000000000bb" : null, qualifications: [], equipment: [], version: 1 };
      const omonimi = operatori.filter((o) => o.first_name === c.first_name && o.last_name === c.last_name).map((o) => o.id);
      operatori.push(nuovo);
      const conto = c.new_account && { id: nuovo.account_id, username: c.new_account.username, display_name: c.new_account.display_name ?? `${c.first_name} ${c.last_name}`, role_code: "operatore", status: "in_attesa", site_ids: [sedeA.id], version: 1, created_at: T0, updated_at: T0 };
      return json(201, { operator: pubblico(nuovo), homonym_operator_ids: omonimi, account: conto ?? null, password_temporanea: conto ? "Temp-Op-Una-Volta-7" : null, temp_expires_at: conto ? "2026-12-15T09:00:00Z" : null });
    }
    // Sforamenti (W-STA-006): fine alle 10 = dentro il turno (422); altrimenti 30 minuti oltre la fine prevista.
    const so = /\/operators\/([^/]+)\/overruns$/.exec(percorso);
    if (so) {
      const lista = sforamenti.get(so[1]!) ?? [];
      if (r.method === "GET") return json(200, { items: [...lista].reverse() });
      const c = corpo as { service_date: string; ended_at: string; reason: string; client_event_id: string };
      const gia = lista.find((x) => x["client_event_id"] === c.client_event_id);
      if (gia) return json(201, gia);
      if (c.ended_at.includes("T10:")) return campo422("ended_at", "entro_il_turno");
      const fine = new Date(c.ended_at);
      const voce = { id: `f0000000-0000-4000-8000-00000000000${lista.length + 1}`, operator_id: so[1], site_id: sedeA.id, service_date: c.service_date, ended_at: fine.toISOString(), reported_at: "2026-12-12T09:30:00Z", source: "hub", recorded_by: "22222222-2222-4222-8222-222222222222", reason: c.reason, client_event_id: c.client_event_id, shift_id: "f1000000-0000-4000-8000-000000000001", planned_end: new Date(fine.getTime() - 30 * 60_000).toISOString(), overrun_minutes: 30, conflict: "oltre_turno" };
      sforamenti.set(so[1]!, [...lista, voce]);
      return json(201, voce);
    }
    // Assenze (W-STA-004): qui nessuna; le prove dedicate usano servitoreScenari.
    if (r.method === "GET" && /\/operators\/[^/]+\/unavailability$/.test(percorso)) return json(200, { items: [] });
    const m = /^\/operators\/([^/]+)(\/qualifications|\/equipment|\/account)?$/.exec(percorso.slice(base.length - "/operators".length));
    const o = m ? operatori.find((x) => x.id === m[1]) : undefined;
    if (!m || !o) return problema(404, "operatore_non_disponibile");
    if (r.method === "GET" && !m[2]) return json(200, dettaglio(o));
    const v = versione(r);
    if (v === "manca") return problema(428, "if_match_mancante");
    if (v !== o.version || stato.versioneCambiata) return problema(412, "versione_diversa");
    if (r.method === "PATCH" && !m[2]) {
      const c = corpo as { first_name?: string; last_name?: string; driving_eligible?: boolean; status?: "attivo" | "non_attivo"; reason_code?: string };
      if (c.first_name !== undefined) o.first_name = c.first_name;
      if (c.last_name !== undefined) o.last_name = c.last_name;
      if (c.driving_eligible !== undefined) o.driving_eligible = c.driving_eligible;
      if (c.status) { o.status = c.status; o.status_reason_code = c.status === "non_attivo" ? (c.reason_code ?? null) : null; }
      o.version += 1;
      return json(200, dettaglio(o));
    }
    if (r.method === "PUT" && m[2] === "/qualifications") {
      const ids = (corpo as { qualification_ids: string[] }).qualification_ids;
      const nuove = ids.filter((id) => !o.qualifications.some((x) => x.qualification_id === id));
      if (nuove.some((id) => !QUALIFICHE.find((q) => q.id === id)?.active)) return campo422("qualification_ids", "qualifica_non_disponibile");
      o.qualifications = ids.map((id) => o.qualifications.find((x) => x.qualification_id === id) ?? ass(id));
      o.version += 1;
      return json(200, pubblico(o));
    }
    if (r.method === "PUT" && m[2] === "/equipment") {
      const ids = (corpo as { equipment_type_ids: string[] }).equipment_type_ids;
      const nuovi = ids.filter((id) => !o.equipment.some((x) => x.equipment_type_id === id));
      if (nuovi.some((id) => !DOTAZIONI.find((t) => t.id === id)?.active)) return campo422("equipment_type_ids", "tipo_dotazione_non_disponibile");
      o.equipment = ids.map((id) => o.equipment.find((x) => x.equipment_type_id === id) ?? dot(id));
      o.version += 1;
      return json(200, pubblico(o));
    }
    if (r.method === "POST" && m[2] === "/account") {
      if (o.account_id) return problema(409, "operatore_con_account");
      const c = corpo as { account_id?: string; new_account?: { username: string; display_name?: string } };
      if (c.account_id === "44444444-0000-4000-8000-000000000002") return json(422, { type: "x", title: "x", status: 422, code: "account_non_collegabile", correlation_id: "c", field_errors: [{ field: "account_id", code: "account_non_collegabile" }] });
      o.account_id = c.account_id ?? "44444444-0000-4000-8000-0000000000cc";
      o.version += 1;
      const conto = c.new_account && { id: o.account_id, username: c.new_account.username, display_name: c.new_account.display_name ?? `${o.first_name} ${o.last_name}`, role_code: "operatore", status: "in_attesa", site_ids: [sedeA.id], version: 1, created_at: T0, updated_at: T0 };
      return json(200, { operator: pubblico(o), account: conto ?? null, password_temporanea: conto ? "Temp-Op-Una-Volta-7" : null, temp_expires_at: conto ? "2026-12-15T09:00:00Z" : null });
    }
    return problema(404, "non_trovato");
  });

  return { fetchFinto, chiamate, stato, operatori, eventi, conteggio: (metodo: string, percorso: string) => chiamate.filter((c) => c.metodo === metodo && c.percorso === percorso).length };
}
