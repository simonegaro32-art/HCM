// API simulata per le prove nel browser (L07): ogni richiesta a /api/ passa da page.route, con dati sintetici.
// Nessun backend, nessuna rete esterna: ogni richiesta verso un altro host viene bloccata e fa fallire la prova.
// Il server finto e autoritativo come quello vero: la UI mostra l'esito solo dopo la risposta.
import { createHash } from "node:crypto";
import type { Page, Route } from "@playwright/test";
import { ricerca } from "../unit/datiScenari";
import { creaHub, type OpzioniHub } from "../unit/servitoreHub";

export const RICORRENZA = "ab000000-0000-4000-8000-000000000001";
export const TENANT = "11111111-1111-4111-8111-111111111111";
export const sedeA = { id: "aaaaaaaa-0000-4000-8000-00000000000a", code: "SA", name: "Sede Alfa", timezone: "Europe/Rome" };
export const sedeB = { id: "bbbbbbbb-0000-4000-8000-00000000000b", code: "SB", name: "Sede Beta", timezone: "Europe/Rome" };
export const PWD_PRIMO_ACCESSO = "Temporanea-Prova-1";
export const PWD_NUOVA = "Nuova-Password-Di-Prova-7";
export const PWD_TEMP_CREATA = "TempPwd-Una-Volta-9x";
const ISO = "2026-12-10T09:00:00Z";
/** Due PNG validi di 1×1 pixel (rosso e blu): loghi diversi per due aziende simulate. */
export const PNG_ROSSO = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGM4IScHAAK2AQU0pnWqAAAAAElFTkSuQmCC", "base64");
export const PNG_BLU = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGOQszkBAAGeASMRId8XAAAAAElFTkSuQmCC", "base64");

interface Chiamata { metodo: string; percorso: string; corpo?: unknown; ifMatch?: string | null; chiave?: string | null }
export interface Opzioni {
  sedi: (typeof sedeA)[];
  /** Sessione gia aperta (ricarica della pagina): GET /me risponde 200 senza accesso. */
  autenticato?: boolean;
  /** Il primo accesso dell'account richiede il cambio della password temporanea. */
  primoAccesso?: boolean;
  /** Ruolo del profilo (predefinito: direzione). */
  ruolo?: "direzione" | "amministrativo";
  /** Marchio iniziale dell'azienda simulata (W-CFG-005): nome scelto e logo PNG; assenti = nome di registro, nessun logo. */
  marchio?: { nome?: string; logo?: Buffer; registro?: string } | undefined;
  /** Onboarding non completato (W-CFG-010); assente = 404 come prima (nessun wizard). */
  onboarding?: { prestazione?: boolean } | undefined;
  /** Il catalogo ha la prestazione «Medicazione» (serve alle richieste, W-REQ-003); assente = catalogo delle prestazioni vuoto. */
  prestazioni?: boolean;
  /** Un conflitto operativo aperto su una visita confermata (UI-VIS-11); `fattibile`: la visita e tornata fattibile. */
  conflitto?: { fattibile: boolean } | undefined;
  /** Pagina iniziale, visite, bozze, viste, storico e ricerca (ondata 7 di M06); assente = sede vuota. */
  hub?: OpzioniHub;
}

const json = (route: Route, stato: number, corpo: unknown) =>
  route.fulfill({ status: stato, contentType: "application/json", body: JSON.stringify(corpo) });
const problema = (route: Route, stato: number, code: string) =>
  json(route, stato, { type: "about:blank", title: code, status: stato, code, correlation_id: "c-1" });

const defPercent = { key: "travel_buffer_percent", datatype: "integer", unit: "percent", minimum: 0, maximum: 50, recommended_minimum: 5, recommended_maximum: 20, initial_value: 10, definition_version: 1, provisional: true };

const CONFLITTO = {
  id: "c5000000-0000-4000-8000-000000000001", visit_id: "c6000000-0000-4000-8000-000000000001", occurrence_id: "f0000000-0000-4000-8000-000000000001", request_id: null, operator_id: null, vehicle_id: "b1000000-0000-4000-8000-000000000001",
  cause_code: "fermo_dopo_conferma", reason_codes: ["fermo_dopo_conferma"], source_kind: "fermo_veicolo", state: "aperto", occurrences: 1, detected_at: ISO, last_seen_at: ISO, resolved_at: null, resolved_by: null, resolution_code: null,
  feasibility_state: "non_fattibile", agreed_start: "2026-12-21T08:00:00Z", version: 1,
};

const ANTEPRIMA = "d2000000-0000-4000-8000-000000000001";

export function simulaApi(page: Page, opz: Opzioni) {
  const stato = { autenticato: opz.autenticato ?? false, contesto: null as string | null, passwordCambiata: false, parametro: { valore: 10, revisione: 0, sede: false } };
  const chiamate: Chiamata[] = [];
  const hub = creaHub(opz.hub);
  const conflittoChiuso = { v: false };
  const esterne: string[] = [];
  const conti = [
    { id: "22222222-2222-4222-8222-222222222222", username: "utente.prova", display_name: "Utente Prova", role_code: "direzione", status: "attivo", site_ids: opz.sedi.map((s) => s.id), version: 1, created_at: ISO, updated_at: ISO },
    { id: "33333331-0000-4000-8000-000000000001", username: "anna.verdi", display_name: "Anna Verdi", role_code: "amministrativo", status: "attivo", site_ids: [opz.sedi[0]!.id], version: 3, created_at: ISO, updated_at: ISO },
  ];

  // Cataloghi (W-CFG-007): una qualifica usata da una prestazione; If-Match = version come nel server vero.
  const medicazione = { id: "c0000000-0000-4000-8000-000000000001", code: "MED", name: "Medicazione", active: true };
  const qualifiche = [{ id: "a0000000-0000-4000-8000-000000000001", code: "INF", label: "Infermiere", active: true, version: 1 }];
  const usatoDa = (id: string) => (id === qualifiche[0]!.id ? [medicazione] : []);
  const voceCat = (q: (typeof qualifiche)[number]) => ({ ...q, used_by: usatoDa(q.id) });

  // Marchio (W-CFG-005): If-Match = version, ETag del logo = impronta; i byte vengono dal file caricato.
  const registro = opz.marchio?.registro ?? "Azienda Prova";
  const marchio = { nome: opz.marchio?.nome ?? (null as string | null), logo: opz.marchio?.logo ?? (null as Buffer | null), version: opz.marchio?.nome || opz.marchio?.logo ? 1 : 0 };
  const verMarchio = () => ({
    display_name: marchio.nome ?? registro, registry_name: registro, name_is_custom: marchio.nome !== null, has_logo: marchio.logo !== null,
    logo_sha256: marchio.logo ? createHash("sha256").update(marchio.logo).digest("hex") : null, logo_url: marchio.logo ? `/api/v1/tenants/${TENANT}/branding/logo` : null, version: marchio.version,
  });

  // Onboarding (W-CFG-010): minimi ricalcolati dallo stato simulato, If-Match = version, 409 dopo il completamento.
  const ob = { passo: "azienda", confermati: false, completato: false, version: 0 };
  const ORDINE_OB = ["azienda", "sedi", "qualifiche", "operatori", "veicoli", "prestazioni", "turni", "parametri", "verifica"];
  const REQ_OB: Record<string, string> = { sedi: "sedi_mancanti", qualifiche: "qualifica_mancante", operatori: "operatore_mancante", veicoli: "veicolo_mancante", prestazioni: "prestazione_mancante", parametri: "parametri_non_confermati" };
  const mancantiOb = () => [
    ...(qualifiche.some((q) => q.active) ? [] : ["qualifica_mancante"]),
    ...(opz.onboarding?.prestazione ? [] : ["prestazione_mancante"]),
    ...(ob.confermati ? [] : ["parametri_non_confermati"]),
  ];
  const verOb = () => {
    const m = mancantiOb();
    return {
      steps: ORDINE_OB.map((k) => ({ key: k, available: true, required: k in REQ_OB, ready: !m.includes(REQ_OB[k] ?? "") })),
      current_step: ob.passo, parameters_confirmed: ob.confermati, parameters_confirmed_at: ob.confermati ? ISO : null, completed: ob.completato,
      completed_at: ob.completato ? ISO : null, missing: ob.completato ? [] : m, can_complete: !ob.completato && m.length === 0,
      can_confirm_parameters: !ob.completato && !ob.confermati && (opz.ruolo ?? "direzione") === "direzione", version: ob.version,
    };
  };

  // Operatori (W-STA-001): elenco, creazione, dettaglio e sostituzione delle qualifiche; If-Match = version.
  const pazienti: { id: string; first_name: string; last_name: string; phone: string; version: number }[] = [];
  // Pianificazione simulata (W-HUB-006): le proposte hanno un digest che il test puo cambiare per provare il 412.
  const pian = { corse: new Map<string, ReturnType<typeof mkProposta>[]>(), proposte: new Map<string, ReturnType<typeof mkProposta>>(), ricevute: new Map<string, unknown>(), confermate: new Set<string>(), alternative: [] as { service_date: string; first_start: string; slots_count: number }[] };
  let nProp = 0;
  const mkProposta = (run: string, rank: number, kind: "slot" | "serie", changes: unknown[]) => {
    nProp += 1;
    const p = { id: `d1000000-0000-4000-8000-${String(nProp).padStart(12, "0")}`, run_id: run, rank, kind, state: "disponibile", feasibility_result: "fattibile", expires_at: "2026-12-30T09:15:00Z", digest: `${"a".repeat(63)}${nProp % 10}`, changes };
    pian.proposte.set(p.id, p);
    return p;
  };
  const rqId = () => richiesteServizio.at(-1)?.id ?? "e0000000-0000-4000-8000-000000000100";
  const annullate = new Set<number>();
  const richiesteServizio: { id: string; patient_id: string; patient_display: string; priority: string; deadline: string | null; state: string; version: number; lines: { line_no: number; requested_date: string | null; service_name: string; recurrence: unknown }[] }[] = [];
  const ricevuteRq = new Map<string, { impronta: string; id: string }>();
  const operatori: { id: string; code: string; first_name: string; last_name: string; main_site_id: string; status: string; status_reason_code: null; driving_eligible: boolean; account_id: null; qualifications: { qualification_id: string; code: string; label: string; valid_from: string }[]; equipment: never[]; missing_equipment: never[]; version: number }[] = [];

  // Trasferimenti tra sedi (W-STA-002): richieste e candidati; If-Match = version, 412 se superata, 409 se gia decisa.
  const richieste: { id: string; origin_site_id: string; destination_site_id: string; operator_id: string | null; qualification_id: string | null; starts_at: string; ends_at: string; state: string; requested_at: string; requested_by: string; decided_at: string | null; decided_by: string | null; assignment_id: string | null; version: number }[] = [];
  const candidati = [{ id: "b0000000-0000-4000-8000-000000000001", code: "B-001", first_name: "Sara", last_name: "Rossi", qualifications: [{ qualification_id: "a0000000-0000-4000-8000-000000000001", code: "INF", label: "Infermiere" }] }];
  const sedeDettaglio = (id: string) => opz.sedi.find((x) => x.id === id);
  const profilo = () => ({
    account_id: conti[0]!.id, role: opz.ruolo ?? "direzione", display_name: "Utente Prova", site_ids: opz.sedi.map((s) => s.id), session_id: null,
    tenant_id: TENANT, tenant_name: registro, sites: opz.sedi, context_site_id: stato.contesto, totp_active: false, recovery_email_verified: false,
  });
  const parametroSede = () => {
    const p = stato.parametro;
    return {
      definition: defPercent, value: p.valore, origin: p.sede ? "site" : "initial", inherited_value: 10, inherited_origin: "initial", inherited_revision_no: 0,
      site_revision_no: p.revisione, outside_recommended: p.valore < 5 || p.valore > 20, history: [],
    };
  };

  const gestisci = async (route: Route) => {
    const r = route.request();
    const percorso = new URL(r.url()).pathname;
    const metodo = r.method();
    const corpo = metodo === "GET" || metodo === "DELETE" || percorso.endsWith("/branding/logo") || percorso.endsWith("/files") ? undefined : (r.postDataJSON() as Record<string, unknown> | null) ?? undefined;
    chiamate.push({ metodo, percorso, ...(corpo ? { corpo } : {}), ifMatch: r.headers()["if-match"] ?? null, chiave: r.headers()["idempotency-key"] ?? null });
    const chiave = `${metodo} ${percorso}`;
    const radice = `/api/v1/tenants/${TENANT}`;

    if (chiave === "POST /api/v1/auth/login") {
      const c = corpo as { password?: string } | undefined;
      if (opz.primoAccesso && c?.password === PWD_PRIMO_ACCESSO) return json(route, 200, { status: "password_change_required", challenge: "sfida-1" });
      return problema(route, 401, "credenziali_non_valide");
    }
    if (chiave === "POST /api/v1/auth/password/initial-change") {
      const c = corpo as { challenge?: string; new_password?: string } | undefined;
      if (c?.challenge !== "sfida-1" || c.new_password !== PWD_NUOVA) return problema(route, 401, "sfida_non_valida");
      stato.passwordCambiata = true;
      stato.autenticato = true;
      return json(route, 200, { status: "authenticated" });
    }
    if (chiave === "POST /api/v1/auth/logout") {
      stato.autenticato = false;
      stato.contesto = null;
      return route.fulfill({ status: 204 });
    }
    if (!stato.autenticato) return problema(route, 401, "non_autenticato");
    const corpoHub = r.postData();
    const dellHub = await hub.risposta(new Request(r.url(), { method: r.method(), headers: { "if-match": r.headers()["if-match"] ?? "", "content-type": r.headers()["content-type"] ?? "", "x-hcm-file-name": r.headers()["x-hcm-file-name"] ?? "" }, ...(corpoHub ? { body: corpoHub } : {}) }));
    if (dellHub && percorso.endsWith("/content") && dellHub.ok) return route.fulfill({ status: 200, contentType: "application/octet-stream", body: Buffer.from(await dellHub.arrayBuffer()) });
    if (dellHub) return dellHub.status === 204 ? route.fulfill({ status: 204 }) : json(route, dellHub.status, await dellHub.json());

    if (chiave === "GET /api/v1/me") return json(route, 200, profilo());
    if (chiave === `GET ${radice}/sites`) return json(route, 200, { items: opz.sedi });
    if (chiave === "POST /api/v1/me/context") {
      const sede = opz.sedi.find((s) => s.id === (corpo as { site_id?: string } | undefined)?.site_id);
      if (!sede) return problema(route, 404, "sede_non_trovata");
      stato.contesto = sede.id;
      return json(route, 200, { site_id: sede.id });
    }
    if (chiave === `GET ${radice}/parameters`) return problema(route, 403, "ruolo_non_ammesso");
    const urlSede = `${radice}/sites/${stato.contesto}/parameters`;
    if (chiave === `GET ${urlSede}`) return json(route, 200, { items: [parametroSede()] });
    if (chiave === `PUT ${urlSede}/travel_buffer_percent`) {
      const c = corpo as { value: number; confirm_outside_recommended: boolean };
      const fuori = c.value < 5 || c.value > 20;
      if (fuori && !c.confirm_outside_recommended) {
        return json(route, 422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "confirm_outside_recommended", code: "conferma_richiesta" }] });
      }
      stato.parametro = { valore: c.value, revisione: stato.parametro.revisione + 1, sede: true };
      return json(route, 200, parametroSede());
    }
    if (chiave === `DELETE ${urlSede}/travel_buffer_percent`) {
      stato.parametro = { valore: 10, revisione: stato.parametro.revisione + 1, sede: false };
      return json(route, 200, parametroSede());
    }
    if (chiave === `GET ${radice}/qualifications`) return json(route, 200, { items: qualifiche.map(voceCat) });
    if (chiave === `GET ${radice}/services` && opz.prestazioni) {
      return json(route, 200, { items: [{ ...medicazione, version: 1, current_revision: { id: "d0000000-0000-4000-8000-000000000001", revision_no: 1, duration_s: 1800, effective_at: ISO, actor_account_id: conti[0]!.id, roles: [{ qualification_id: qualifiche[0]!.id, code: "INF", label: "Infermiere", count: 1 }], equipment: [] } }] });
    }
    if (chiave === `GET ${radice}/equipment-types` || chiave === `GET ${radice}/services`) return json(route, 200, { items: [] });
    if (chiave === `POST ${radice}/qualifications`) {
      if (opz.ruolo === "amministrativo") return problema(route, 403, "permesso_negato"); // senza delega su tutte le sedi
      const c = corpo as { code: string; label: string };
      const nuova = { id: "a0000000-0000-4000-8000-000000000009", code: c.code, label: c.label, active: true, version: 1 };
      qualifiche.push(nuova);
      return json(route, 201, voceCat(nuova));
    }
    const mq = percorso.startsWith(`${radice}/qualifications/`) && metodo === "PATCH" ? qualifiche.find((q) => percorso.endsWith(q.id)) : undefined;
    if (mq) {
      if (r.headers()["if-match"] !== `"${mq.version}"`) return problema(route, 412, "versione_diversa");
      const c = corpo as { label?: string; active?: boolean };
      if (c.label !== undefined) mq.label = c.label;
      if (c.active !== undefined) mq.active = c.active;
      mq.version += 1;
      return json(route, 200, voceCat(mq));
    }
    if (chiave === `GET ${radice}/branding`) return json(route, 200, verMarchio());
    if (chiave === `GET ${radice}/branding/logo`) {
      if (!marchio.logo) return problema(route, 404, "logo_assente");
      return route.fulfill({ status: 200, contentType: "image/png", body: marchio.logo, headers: { etag: `"${createHash("sha256").update(marchio.logo).digest("hex")}"`, "cache-control": "private, no-cache" } });
    }
    if (chiave === `PATCH ${radice}/branding` || chiave === `PUT ${radice}/branding/logo` || chiave === `DELETE ${radice}/branding/logo`) {
      if (opz.ruolo === "amministrativo") return problema(route, 403, "permesso_negato"); // senza delega su tutte le sedi
      if (r.headers()["if-match"] !== `"${marchio.version}"`) return problema(route, 412, "versione_diversa");
      if (metodo === "PATCH") marchio.nome = (corpo as { display_name: string | null }).display_name;
      else if (metodo === "DELETE") marchio.logo = null;
      else {
        const byte = r.postDataBuffer();
        if (!byte || !byte.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))) {
          return json(route, 422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "logo", code: "logo_non_png" }] });
        }
        marchio.logo = byte;
      }
      marchio.version += 1;
      return json(route, 200, verMarchio());
    }
    if (opz.onboarding && percorso.startsWith(`${radice}/onboarding`)) {
      if (chiave === `GET ${radice}/onboarding`) return json(route, 200, verOb());
      if (ob.completato) return problema(route, 409, "onboarding_completato");
      if (r.headers()["if-match"] !== `"${ob.version}"`) return problema(route, 412, "versione_diversa");
      if (chiave === `PUT ${radice}/onboarding/progress`) ob.passo = (corpo as { current_step: string }).current_step;
      else if (chiave === `POST ${radice}/onboarding/parameters/confirm`) ob.confermati = true;
      else if (chiave === `POST ${radice}/onboarding/complete`) {
        if (mancantiOb().length) return problema(route, 409, "prerequisiti_mancanti");
        ob.completato = true;
      } else return problema(route, 404, "non_trovato");
      ob.version += 1;
      return json(route, 200, verOb());
    }
    const basePz = `${radice}/sites/${stato.contesto}/patients`;
    if (percorso === basePz || percorso.startsWith(`${basePz}/`) || percorso.endsWith("/addresses/geocode")) {
      if (chiave === `GET ${basePz}`) return json(route, 200, { items: pazienti.map(({ id, first_name, last_name, phone, version }) => ({ id, first_name, last_name, phone, version })), next_cursor: null, as_of: ISO });
      if (chiave === `POST ${basePz}`) {
        const c = corpo as { first_name: string; last_name: string; phone: string };
        const nuovo = { id: `c0000000-0000-4000-8000-00000000010${pazienti.length}`, first_name: c.first_name, last_name: c.last_name, phone: c.phone, version: 1 };
        pazienti.push(nuovo);
        return json(route, 201, { ...nuovo, created_at: ISO, address: null, homonym_ids: [] });
      }
      const pz = pazienti.find((x) => percorso === `${basePz}/${x.id}` || percorso === `${basePz}/${x.id}/addresses`);
      if (!pz) return problema(route, 404, "paziente_non_disponibile");
      if (percorso.endsWith("/addresses")) return json(route, 200, { items: [] });
      if (metodo === "GET") return json(route, 200, { ...pz, created_at: ISO, address: null, homonym_ids: [] });
      if (metodo === "PATCH") {
        if (r.headers()["if-match"] !== `"${pz.version}"`) return problema(route, 412, "versione_diversa");
        Object.assign(pz, corpo as object);
        pz.version += 1;
        return json(route, 200, { ...pz, created_at: ISO, address: null, homonym_ids: [] });
      }
    }
    // Pianificazione (W-HUB-006): ricerca slot (5 + cursore), proposte con digest = If-Match, conferma con ricevuta e 412/409.
    const basePian = `${radice}/sites/${stato.contesto}/planning`;
    if (percorso.startsWith(`${basePian}/`)) {
      const resto = percorso.slice(basePian.length);
      if (resto === "/scenario-searches" && metodo === "POST") return json(route, 200, ricerca());
      if (/^\/scenarios\/[^/]+\/confirm$/.test(resto)) { conflittoChiuso.v = true; return json(route, 200, { scenario_id: resto.split("/")[2], schedule_revision_id: ANTEPRIMA, revision_no: 9, revalidated: false, visits: ricerca().scenarios[1]!.changes.map((x) => ({ visit_id: x.visit_id, occurrence_id: x.change.occurrence_id })), unresolved_visit_ids: [] }); }
      if (resto.startsWith("/conflicts")) {
        const items = opz.conflitto && !conflittoChiuso.v ? [CONFLITTO] : [];
        if (resto === "/conflicts") return json(route, 200, { items, next_cursor: null, open_count: items.length, as_of: ISO });
        if (resto === `/conflicts/${CONFLITTO.id}/search-remedies`) return json(route, 200, { conflict_id: CONFLITTO.id, feasibility_state: "non_fattibile", reason_codes: CONFLITTO.reason_codes, as_of: ISO, remedies: [{ kind: "veicolo", change: { occurrence_id: CONFLITTO.occurrence_id, proposed_start: "2026-12-21T08:00:00Z", proposed_end: "2026-12-21T08:30:00Z", duration_s: 1800, vehicle_id: "b1000000-0000-4000-8000-000000000002", planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T08:50:00Z", assignments: [{ occurrence_role_slot_id: "c1000000-0000-4000-8000-000000000001", operator_id: "a1000000-0000-4000-8000-000000000001", member_role: "conducente" }] } }] });
        if (r.headers()["if-match"] !== '"1"') return problema(route, 412, "versione_diversa");
        if (!opz.conflitto?.fattibile) return problema(route, 409, "conflitto_non_risolto");
        conflittoChiuso.v = true;
        return json(route, 200, { ...CONFLITTO, state: "verificato", version: 2 });
      }
      // Modifica assistita (W-HUB-009): l'anteprima non cambia nulla; la conferma vuole digest, chiave e motivo e chiude il conflitto.
      if (resto === "/manual-previews" && metodo === "POST") {
        const c = corpo as { visit_id: string; vehicle_id?: string };
        const veicoli = ["b1000000-0000-4000-8000-000000000001", "b1000000-0000-4000-8000-000000000002"];
        const piano = (v: string) => ({ occurrence_id: CONFLITTO.occurrence_id, proposed_start: "2026-12-21T08:00:00Z", proposed_end: "2026-12-21T08:30:00Z", duration_s: 1800, vehicle_id: v, planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T08:50:00Z", assignments: [{ occurrence_role_slot_id: "c1000000-0000-4000-8000-000000000001", operator_id: "a1000000-0000-4000-8000-000000000001", member_role: "conducente" }] });
        const cambiato = c.vehicle_id !== undefined && c.vehicle_id !== veicoli[0];
        return json(route, 200, {
          id: cambiato ? ANTEPRIMA : null, digest: cambiato ? "a".repeat(64) : null, expires_at: cambiato ? "2026-12-14T09:15:00Z" : null, visit_id: c.visit_id, occurrence_id: CONFLITTO.occurrence_id, request_id: rqId(),
          window_start: "2026-12-21T07:00:00Z", window_end: "2026-12-21T11:00:00Z", feasible: cambiato, violations: cambiato ? [] : ["veicolo_indisponibile"], current: piano(veicoli[0]!), proposed: piano(c.vehicle_id ?? veicoli[0]!), affected_visit_ids: [], address_changed: false,
          changed_fields: cambiato ? ["vehicle"] : [], patient_verification_required: false, missing_equipment: [], vehicle_changes: [], alternatives: [], compatible_vehicle_ids: [veicoli[1]],
          compatible_operators: [{ occurrence_role_slot_id: "c1000000-0000-4000-8000-000000000001", operator_ids: ["a1000000-0000-4000-8000-000000000001"] }], driver_ids: ["a1000000-0000-4000-8000-000000000001"], as_of: ISO,
        });
      }
      if (resto === `/manual-previews/${ANTEPRIMA}/confirm`) {
        if (r.headers()["if-match"] !== `"${"a".repeat(64)}"`) return problema(route, 412, "digest_diverso");
        if (!r.headers()["idempotency-key"]) return problema(route, 428, "chiave_mancante");
        if (!(corpo as { reason_code: string | null }).reason_code) return problema(route, 422, "motivo_mancante");
        conflittoChiuso.v = true;
        return json(route, 200, { preview_id: ANTEPRIMA, visit_id: CONFLITTO.visit_id, occurrence_id: CONFLITTO.occurrence_id, schedule_revision_id: "f1000000-0000-4000-8000-000000000001", revision_no: 2, revalidated: false });
      }
      if (resto === "/slot-searches" && metodo === "POST") {
        const c = corpo as { occurrence_id?: string; request_id?: string; include_alternative_dates?: boolean };
        const occ = c.occurrence_id ?? "f0000000-0000-4000-8000-000000000000";
        const ids = c.request_id ? ["f0000000-0000-4000-8000-000000000000", "f0000000-0000-4000-8000-000000000001", "f0000000-0000-4000-8000-000000000002"] : [occ];
        const giorno = (id: string) => ({ "000000000000": "2026-12-21", "000000000001": "2026-12-23", "000000000002": "2026-12-28" })[id.slice(-12)] ?? "2026-12-21";
        const h = (n: number) => String(n).padStart(2, "0");
        const cambio = (id: string, k: number) => ({ occurrence_id: id, proposed_start: `${giorno(id)}T${h(8 + k)}:00:00Z`, proposed_end: `${giorno(id)}T${h(8 + k)}:30:00Z`, duration_s: 1800, vehicle_id: "b1000000-0000-4000-8000-000000000001", planned_departure: `${giorno(id)}T${h(7 + k)}:40:00Z`, planned_return: `${giorno(id)}T${h(9 + k)}:00:00Z`, assignments: [{ occurrence_role_slot_id: "c1000000-0000-4000-8000-000000000001", operator_id: "a1000000-0000-4000-8000-000000000001", member_role: "conducente" }] });
        const corsa = `e1000000-0000-4000-8000-00000000000${pian.corse.size + 1}`;
        const lista = c.request_id ? [mkProposta(corsa, 1, "serie", ids.map((i) => cambio(i, 0)))] : [0, 1, 2, 3, 4, 5].map((k) => mkProposta(corsa, k + 1, "slot", [cambio(occ, k)]));
        pian.corse.set(corsa, lista);
        return json(route, 200, { id: corsa, kind: c.request_id ? "serie" : "slot", request_id: rqId(), result_class: "FEASIBLE", diagnostic_codes: [], reference_at: ISO, proposals: lista.slice(0, 5), next_cursor: lista.length > 5 ? 5 : null, alternative_dates: c.include_alternative_dates ? pian.alternative : [], uncovered: [] });
      }
      // Urgenza (W-URG-001): una proposta sul territorio che ritarda una visita gia confermata.
      if (resto === "/urgent-searches" && metodo === "POST") {
        const c = corpo as { occurrence_id: string };
        const corsa = `e1000000-0000-4000-8000-00000000000${pian.corse.size + 1}`;
        const p = Object.assign(mkProposta(corsa, 1, "slot", [{ occurrence_id: c.occurrence_id, proposed_start: "2026-12-21T08:45:00Z", proposed_end: "2026-12-21T09:15:00Z", duration_s: 1800, vehicle_id: "b1000000-0000-4000-8000-000000000001", planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T10:10:00Z", assignments: [{ occurrence_role_slot_id: "c1000000-0000-4000-8000-000000000001", operator_id: "a1000000-0000-4000-8000-000000000001", member_role: "conducente" }], other_stops: [{ visit_id: CONFLITTO.visit_id, start: "2026-12-21T09:15:00Z", end: "2026-12-21T09:45:00Z" }] }] as never), {
          kind: "urgente", search_level: "territorio", route_in_progress: true, urgent_impacts: [{ visit_id: CONFLITTO.visit_id, agreed_start: "2026-12-21T09:15:00Z", previous_start: "2026-12-21T09:15:00Z", expected_start: "2026-12-21T09:23:00Z", delay_minutes: 8, max_delay_minutes: 30 }],
        });
        pian.corse.set(corsa, [p]);
        const livelli = [{ level: "territorio", outcome: "trovati", complete: true, codes: {} }, { level: "sede", outcome: "esaurito", complete: true, codes: { veicolo_indisponibile: 4 } }, { level: "riorganizzazione", outcome: "non_disponibile", complete: false, codes: {} }];
        return json(route, 200, { id: corsa, kind: "urgente", request_id: rqId(), result_class: "FEASIBLE", diagnostic_codes: [], reference_at: ISO, proposals: [p], next_cursor: null, alternative_dates: [], uncovered: [], levels: livelli });
      }
      const ms = /^\/slot-searches\/([^/]+)$/.exec(resto);
      if (ms && metodo === "GET") {
        const lista = pian.corse.get(ms[1]!) ?? [];
        const da = Number(new URL(r.url()).searchParams.get("cursor") ?? 0);
        return json(route, 200, { id: ms[1], kind: "slot", request_id: rqId(), result_class: "FEASIBLE", diagnostic_codes: [], reference_at: ISO, proposals: lista.slice(da, da + 5), next_cursor: da + 5 < lista.length ? da + 5 : null, alternative_dates: [], uncovered: [] });
      }
      const mp = /^\/proposals\/([^/]+)(\/confirm)?$/.exec(resto);
      const prop = mp ? pian.proposte.get(mp[1]!) : undefined;
      if (!mp || !prop) return problema(route, 404, "risorsa_non_disponibile");
      if (metodo === "GET") return json(route, 200, prop);
      const k = r.headers()["idempotency-key"];
      if (!k || !r.headers()["if-match"]) return problema(route, 428, "precondizione_richiesta");
      const c = corpo as { selected_occurrence_ids: string[]; patient_verifications: { outcome: string }[] };
      const prec = pian.ricevute.get(k);
      if (prec) return json(route, 200, prec);
      if (r.headers()["if-match"] !== `"${prop.digest}"`) return problema(route, 412, "versione_diversa");
      if (c.patient_verifications.length !== c.selected_occurrence_ids.length) return problema(route, 422, "richiesta_non_valida");
      const esito = { proposal_id: prop.id, schedule_revision_id: "f1000000-0000-4000-8000-000000000001", revision_no: 1, revalidated: false, route_in_progress: (prop as { kind?: string }).kind === "urgente", visits: c.selected_occurrence_ids.map((o, i) => ({ occurrence_id: o, visit_id: `f2000000-0000-4000-8000-00000000000${i}` })) };
      for (const o of c.selected_occurrence_ids) pian.confermate.add(o);
      pian.ricevute.set(k, esito);
      return json(route, 200, esito);
    }
    // Ricorrenze (ondata 6): anteprima con digest fisso, applicata solo con lo stesso digest.
    if (percorso.startsWith(`${radice}/sites/${stato.contesto}/recurrences/${RICORRENZA}/`)) {
      const esito = { recurrence_id: RICORRENZA, request_id: richiesteServizio[0]!.id };
      if (percorso.endsWith("/preview-change")) return json(route, 200, { ...esito, kind: "termine", digest: "c".repeat(64), from_date: "2026-12-28", added: [], removed: [{ occurrence_id: "f0000000-0000-4000-8000-000000000002", service_date: "2026-12-28", window_start: "2026-12-28T07:00:00Z", window_end: "2026-12-28T11:00:00Z" }], kept: 0, confirmed_visits: [], skipped_dates: [], as_of: ISO });
      if (r.headers()["if-match"] !== `"${"c".repeat(64)}"`) return problema(route, 412, "versione_diversa");
      annullate.add(2);
      return json(route, 200, { ...esito, request_state: "da_pianificare", added: 0, cancelled: 1, cancelled_visits: 0 });
    }
    // Richieste di servizio (W-REQ-003): Idempotency-Key obbligatoria con ricevuta, If-Match = version, duplicate-check, occorrenze.
    const baseRq = `${radice}/sites/${stato.contesto}/requests`;
    if (percorso === baseRq || percorso.startsWith(`${baseRq}/`)) {
      const vista = (q: (typeof richiesteServizio)[number]) => ({ id: q.id, patient_id: q.patient_id, patient_display: q.patient_display, priority: q.priority, intake_at: ISO, deadline: q.deadline, state: q.state, version: q.version, lines_count: q.lines.length });
      const dett = (q: (typeof richiesteServizio)[number]) => ({ ...vista(q), created_at: ISO, pending_transfer_id: null, lines: q.lines });
      if (chiave === `GET ${baseRq}`) {
        const q = new URL(r.url()).searchParams;
        return json(route, 200, { items: richiesteServizio.filter((x) => (!q.get("state") || x.state === q.get("state")) && (!q.get("priority") || x.priority === q.get("priority"))).map(vista), next_cursor: null, as_of: ISO });
      }
      if (chiave === `POST ${baseRq}`) {
        const k = r.headers()["idempotency-key"];
        if (!k) return problema(route, 428, "precondizione_richiesta");
        const c = corpo as { patient_id: string; priority?: string; lines: { service_id: string; requested_date?: string | null; recurrence?: { weekdays: number[]; start_date: string; end_date?: string | null; occurrence_count?: number | null } | null; window: { start: string; end: string; mode: string } }[] };
        const prec = ricevuteRq.get(k);
        if (prec) return prec.impronta === JSON.stringify(corpo) ? json(route, 201, dett(richiesteServizio.find((x) => x.id === prec.id)!)) : problema(route, 409, "chiave_riutilizzata");
        const pz = pazienti.find((x) => x.id === c.patient_id);
        if (!pz) return problema(route, 404, "risorsa_non_disponibile");
        if (c.lines.some((l) => l.requested_date === "2026-03-29" && l.window.start === "03:00")) return json(route, 422, { type: "x", title: "x", status: 422, code: "richiesta_non_valida", correlation_id: "c", field_errors: [{ field: "lines", code: "finestra_inesistente" }], dates: ["2026-03-29"] });
        const nuova = {
          id: `e0000000-0000-4000-8000-00000000010${richiesteServizio.length}`, patient_id: pz.id, patient_display: `${pz.first_name} ${pz.last_name}`, priority: c.priority ?? "ordinaria", deadline: null as string | null, state: "bozza", version: 1,
          lines: c.lines.map((l, i) => ({
            line_no: i + 1, kind: l.recurrence ? "ricorrente" : "singola", requested_date: l.requested_date ?? null, service_id: l.service_id, service_revision_id: "d0000000-0000-4000-8000-000000000001", service_name: "Medicazione", authorized_duration_s: 1800,
            window: l.window, recurrence: l.recurrence ? { id: RICORRENZA, ended_from: null, end_date: null, occurrence_count: null, ...l.recurrence } : null, extra_roles: [], extra_equipment: [], occurrences: l.recurrence ? (l.recurrence.occurrence_count ?? 3) : 1,
          })),
        };
        richiesteServizio.push(nuova);
        ricevuteRq.set(k, { impronta: JSON.stringify(corpo), id: nuova.id });
        return json(route, 201, dett(nuova));
      }
      const rq = richiesteServizio.find((x) => percorso === `${baseRq}/${x.id}` || percorso.startsWith(`${baseRq}/${x.id}/`));
      if (!rq) return problema(route, 404, "risorsa_non_disponibile");
      if (percorso.endsWith("/duplicate-check")) return json(route, 200, { duplicates: opz.prestazioni && richiesteServizio.length > 1 ? [{ request_id: richiesteServizio[0]!.id, line_no: 1, date: "2026-12-21" }] : [], truncated: false });
      if (percorso.endsWith("/occurrences")) {
        const d = rq.lines.flatMap((l) => (l.requested_date ? [l.requested_date] : ["2026-12-21", "2026-12-23", "2026-12-28"]).map((x) => ({ l, x })));
        return json(route, 200, { items: rq.state === "da_pianificare" ? d.map(({ l, x }, i) => ({ id: `f0000000-0000-4000-8000-00000000000${i}`, line_no: l.line_no, occurrence_key: `s:${x}`, intended_date: x, window_start: `${x}T07:00:00Z`, window_end: `${x}T11:00:00Z`, planning_state: annullate.has(i) ? "annullata" : "da_pianificare", version: 1, cancellation: annullate.has(i) ? { reason_code: "richiesta_paziente", scope: "singola", cancelled_at: ISO, visit_id: null } : null, role_slots: [], equipment: [] })).filter((o) => !pian.confermate.has(o.id)) : [], next_cursor: null });
      }
      const annulla = /\/occurrences\/f0000000-0000-4000-8000-00000000000(\d)\/cancel$/.exec(percorso);
      if (annulla) {
        if (r.headers()["if-match"] !== '"1"') return problema(route, 412, "versione_diversa");
        annullate.add(Number(annulla[1]));
        return json(route, 200, { occurrence_id: `f0000000-0000-4000-8000-00000000000${annulla[1]}`, visit_id: null, request_id: rq.id, state: "annullata", reason_code: (corpo as { reason_code: string }).reason_code, request_state: rq.state });
      }
      if (percorso.endsWith("/transfer")) {
        richiesteServizio.splice(richiesteServizio.indexOf(rq), 1);
        return json(route, 200, { id: "ac000000-0000-4000-8000-000000000001", request_id: rq.id, from_site_id: stato.contesto, ...(corpo as object), state: "in_attesa", transferred_at: ISO, claimed_at: null });
      }
      if (metodo === "GET") return json(route, 200, dett(rq));
      if (metodo === "PATCH") {
        if (r.headers()["if-match"] !== `"${rq.version}"`) return problema(route, 412, "versione_diversa");
        const c = corpo as { priority?: string; state?: string };
        if (c.priority) rq.priority = c.priority;
        if (c.state) rq.state = c.state;
        rq.version += 1;
        return json(route, 200, dett(rq));
      }
    }
    const baseOp = `${radice}/sites/${stato.contesto}/operators`;
    if (chiave === `GET ${baseOp}`) return json(route, 200, { items: operatori, next_cursor: null, as_of: ISO });
    if (chiave === `POST ${baseOp}`) {
      const c = corpo as { code: string; first_name: string; last_name: string; driving_eligible?: boolean };
      if (operatori.some((o) => o.code === c.code)) return problema(route, 409, "codice_operatore_esistente");
      const nuovo = { id: `d0000000-0000-4000-8000-00000000010${operatori.length}`, code: c.code, first_name: c.first_name, last_name: c.last_name, main_site_id: stato.contesto!, status: "attivo", status_reason_code: null, driving_eligible: c.driving_eligible ?? true, account_id: null, qualifications: [], equipment: [], missing_equipment: [], version: 1 };
      operatori.push(nuovo);
      return json(route, 201, { operator: nuovo, homonym_operator_ids: [], account: null, password_temporanea: null, temp_expires_at: null });
    }
    const opQ = percorso.startsWith(`${baseOp}/`) && percorso.endsWith("/qualifications") ? operatori.find((o) => percorso === `${baseOp}/${o.id}/qualifications`) : undefined;
    if (opQ && metodo === "PUT") {
      if (r.headers()["if-match"] !== `"${opQ.version}"`) return problema(route, 412, "versione_diversa");
      const ids = (corpo as { qualification_ids: string[] }).qualification_ids;
      opQ.qualifications = ids.flatMap((id) => qualifiche.filter((q) => q.id === id).map((q) => ({ qualification_id: q.id, code: q.code, label: q.label, valid_from: "2026-12-12" })));
      opQ.version += 1;
      return json(route, 200, opQ);
    }
    const baseSede = `${radice}/sites/${stato.contesto}`;
    if (chiave === `GET ${baseSede}/transfer-requests`) {
      const q = new URL(r.url()).searchParams;
      const proprie = richieste.filter((x) => (q.get("direction") === "out" ? x.destination_site_id : x.origin_site_id) === stato.contesto && (!q.get("state") || x.state === q.get("state")));
      return json(route, 200, { items: proprie, next_cursor: null, as_of: ISO });
    }
    if (chiave === `GET ${baseSede}/transfer-candidates`) return new URL(r.url()).searchParams.get("origin_site_id") === opz.sedi[1]?.id ? json(route, 200, { items: candidati, next_cursor: null, as_of: ISO }) : problema(route, 404, "risorsa_non_disponibile");
    if (chiave === `POST ${baseSede}/transfer-requests`) {
      const c = corpo as { origin_site_id: string; operator_id?: string; qualification_id?: string; starts_at: string; ends_at: string };
      const nuova = { id: `a1000000-0000-4000-8000-00000000010${richieste.length}`, origin_site_id: c.origin_site_id, destination_site_id: stato.contesto!, operator_id: c.operator_id ?? null, qualification_id: c.qualification_id ?? null, starts_at: new Date(c.starts_at).toISOString(), ends_at: new Date(c.ends_at).toISOString(), state: "in_attesa", requested_at: ISO, requested_by: conti[0]!.id, decided_at: null, decided_by: null, assignment_id: null, version: 1 };
      richieste.push(nuova);
      return json(route, 201, nuova);
    }
    const decisione = new RegExp(`^${baseSede}/transfer-requests/([^/]+)/(accept|reject|withdraw)$`).exec(percorso);
    if (decisione && metodo === "POST") {
      const x = richieste.find((y) => y.id === decisione[1]);
      if (!x) return problema(route, 404, "risorsa_non_disponibile");
      if (r.headers()["if-match"] !== `"${x.version}"`) return problema(route, 412, "versione_diversa");
      if (x.state !== "in_attesa") return problema(route, 409, "transizione_non_valida");
      x.state = decisione[2] === "accept" ? "accettata" : decisione[2] === "reject" ? "rifiutata" : "ritirata";
      x.version += 1;
      if (decisione[2] !== "accept") return json(route, 200, x);
      const persona = x.operator_id ?? (corpo as { operator_id?: string } | undefined)?.operator_id;
      if (!persona) return json(route, 422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "operator_id", code: "operatore_non_idoneo" }] });
      return json(route, 200, { request: x, assignment: { id: "f0000000-0000-4000-8000-000000000001", operator_id: persona, origin_site_id: x.origin_site_id, destination_site_id: x.destination_site_id, starts_at: x.starts_at, ends_at: x.ends_at, state: "programmata", ended_early: false, ended_early_at: null, cancelled_at: null, request_id: x.id, approved_at: ISO, approved_by: conti[0]!.id, version: 1 } });
    }
    // Sedi (UI-CFG-02): dettaglio con version, creazione e modifica.
    const sedeUrl = new RegExp(`^${radice}/sites/([^/]+)$`).exec(percorso);
    if (sedeUrl && metodo === "GET") { const d = sedeDettaglio(sedeUrl[1]!); return d ? json(route, 200, { ...d, address: null, version: 1 }) : problema(route, 404, "sede_non_disponibile"); }
    if (chiave === `POST ${radice}/sites`) {
      const c = corpo as { code: string; name: string; timezone: string };
      const nuova = { id: "cccccccc-0000-4000-8000-00000000000c", code: c.code, name: c.name, timezone: c.timezone };
      opz.sedi.push(nuova);
      return json(route, 201, { ...nuova, address: null, version: 1 });
    }
    if (chiave === `GET ${radice}/accounts`) return json(route, 200, { items: conti, next_cursor: null, as_of: ISO });
    if (chiave === `POST ${radice}/accounts`) {
      const c = corpo as { username: string; display_name: string; role_code: string; site_ids: string[] };
      const nuovo = { id: "33333339-0000-4000-8000-000000000009", ...c, status: "in_attesa", version: 1, created_at: ISO, updated_at: ISO };
      conti.push(nuovo as never);
      return json(route, 201, { account: nuovo, password_temporanea: PWD_TEMP_CREATA, temp_expires_at: "2026-12-13T09:00:00Z" });
    }
    return problema(route, 404, "non_trovato");
  };

  const pronto = (async () => {
    // Tutto cio che non e il server di prova o /api/ viene bloccato: nessuna rete esterna.
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.hostname !== "127.0.0.1") {
        esterne.push(route.request().url());
        return route.abort();
      }
      if (url.pathname.startsWith("/api/")) return gestisci(route);
      return route.continue();
    });
  })();
  return { chiamate, esterne, stato, ob, operatori, pazienti, richiesteServizio, pian, qualifiche, richieste, pronto, conteggio: (metodo: string, percorso: string) => chiamate.filter((c) => c.metodo === metodo && c.percorso === percorso).length };
}
