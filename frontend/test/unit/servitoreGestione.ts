// Server finto della gestione degli account e dei permessi (W-CFG-003 passo 2): risponde come il contratto OpenAPI
// (If-Match, 412/428, 403, 409, 422 con field_errors) sopra il server finto dell'accesso. Nessuna rete, nessun dato reale.
import { vi } from "vitest";
import type { components } from "@hcm/api-types";
import { creaClient } from "../../src/api/client";
import { creaServitore, json, problema, TENANT, type Opzioni } from "./servitore";

type Account = components["schemas"]["AccountPubblico"];
type Vista = components["schemas"]["VistaPermessi"];
type Sessione = components["schemas"]["SessioneAccount"];
type Dispositivo = components["schemas"]["DispositivoAccount"];

export const ISO = "2026-12-10T09:00:00Z";
export const IO = "22222222-2222-4222-8222-222222222222";
export const PWD_TEMP = "TempPwd-Una-Volta-9x";
export const idAccount = (n: number) => `3333333${n}-0000-4000-8000-00000000000${n}`;

const acc = (id: string, username: string, nome: string, ruolo: Account["role_code"], stato: Account["status"], sedi: string[], version: number): Account => ({
  id, username, display_name: nome, role_code: ruolo, status: stato, site_ids: sedi, version, created_at: ISO, updated_at: ISO,
});

export interface OpzioniGestione extends Opzioni {
  /** Pagine dell'elenco: se presente, l'elenco restituisce una pagina alla volta con cursore. */
  paginaDa?: number;
  elencoInErrore?: number;
  /** Il server segnala l'elenco di sessioni e dispositivi come troncato. */
  troncato?: boolean;
}

export const ID_SESSIONE = (n: number) => `5555555${n}-0000-4000-8000-00000000000${n}`;
export const ID_DISPOSITIVO = (n: number) => `6666666${n}-0000-4000-8000-00000000000${n}`;
const NESSUN_WIPE: Dispositivo["wipe"] = { status: "nessuno", requested_at: null, delivered_at: null, acknowledged_at: null, result: null, pending_count: null };

export function avviaGestione(opz: OpzioniGestione) {
  const base = creaServitore(opz);
  const attoreA = opz.ruolo === "A";
  const conti: Account[] = [
    acc(IO, "utente.prova", "Utente Prova", attoreA ? "amministrativo" : "direzione", "attivo", opz.sedi.map((s) => s.id), 1),
    acc(idAccount(1), "anna.verdi", "Anna Verdi", "amministrativo", "attivo", [opz.sedi[0]!.id], 3),
    acc(idAccount(2), "omar.neri", "Omar Neri", "operatore", "in_attesa", [opz.sedi[0]!.id], 1),
    acc(idAccount(3), "sara.bianchi", "Sara Bianchi", "operatore", "sospeso", [opz.sedi.at(-1)!.id], 2),
    acc(idAccount(4), "dario.gialli", "Dario Gialli", "operatore", "disattivato", [opz.sedi.at(-1)!.id], 4),
  ];
  const totp = new Set<string>([idAccount(1)]);
  // Sessioni e dispositivi di prova: Omar Neri (operatore) ha due sessioni e due telefoni; Anna Verdi una sessione web.
  const sessioni = new Map<string, Sessione[]>([
    [idAccount(1), [{ id: ID_SESSIONE(1), client_kind: "web", device_label: "Firefox su Linux", issued_at: ISO, last_activity_at: ISO, expires_at: "2026-12-11T09:00:00Z" }]],
    [idAccount(2), [
      { id: ID_SESSIONE(2), client_kind: "android", device_label: "Telefono di servizio", issued_at: ISO, last_activity_at: ISO, expires_at: "2026-12-12T09:00:00Z" },
      { id: ID_SESSIONE(3), client_kind: "android", device_label: null, issued_at: ISO, last_activity_at: ISO, expires_at: "2026-12-12T10:00:00Z" },
    ]],
  ]);
  const dispositivi = new Map<string, Dispositivo[]>([
    [idAccount(2), [
      { id: ID_DISPOSITIVO(1), platform: "android", created_at: ISO, last_seen_at: ISO, revoked_at: null, revoked_reason: null, wipe: NESSUN_WIPE },
      { id: ID_DISPOSITIVO(2), platform: "android", created_at: ISO, last_seen_at: ISO, revoked_at: ISO, revoked_reason: "admin", wipe: { ...NESSUN_WIPE, status: "confermato", requested_at: ISO, delivered_at: ISO, acknowledged_at: ISO, result: "parziale_pendenti", pending_count: 3 } },
    ]],
  ]);
  const permessi = new Map<string, { version: number; exceptions: Vista["exceptions"]; delegations: Vista["delegations"] }>();
  const registro: { metodo: string; percorso: string; corpo?: unknown; ifMatch?: string | null }[] = [];
  /** Forzatori di errore per una chiave «METODO percorso-finale»: lo stato viene usato una sola volta. */
  const forzati = new Map<string, number>();

  const baseline = (ruolo: Account["role_code"]): Vista["baseline"] => [
    { permission_key: "operativo.calendario.consultare", per: ["PER-028"], value: ruolo === "direzione" ? "A*" : ruolo === "amministrativo" ? "S" : "P", site_ids: [], delegable: false },
    { permission_key: "operativo.piano.confermare", per: ["PER-024"], value: ruolo === "operatore" ? "-" : ruolo === "direzione" ? "A*" : "C", site_ids: [], delegable: false },
    { permission_key: "configurazione.parametri", per: ["PER-053"], value: ruolo === "direzione" ? "S" : ruolo === "amministrativo" ? "Dg" : "-", site_ids: [], delegable: true },
    { permission_key: "statistiche.consultare", per: ["PER-057"], value: ruolo === "direzione" ? "S" : "-", site_ids: [], delegable: false },
    { permission_key: "vietato.storico.alterare", per: ["PER-064"], value: "-", site_ids: [], delegable: false },
  ];
  const stato = (id: string) => permessi.get(id) ?? { version: 1, exceptions: [], delegations: [] };
  const vista = (a: Account): Vista => ({ account_id: a.id, role_code: a.role_code, ...stato(a.id), baseline: baseline(a.role_code) });

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const percorso = url.pathname;
    const radice = `/api/v1/tenants/${TENANT}/accounts`;
    if (!percorso.startsWith(radice) || !base.stato.autenticato) return base.fetchFinto(r);
    const corpo = r.method === "GET" ? undefined : ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined);
    const ifMatch = r.headers.get("if-match");
    registro.push({ metodo: r.method, percorso: percorso.slice(radice.length) || "/", ...(corpo ? { corpo } : {}), ...(ifMatch !== null ? { ifMatch } : {}) });
    const resto = percorso.slice(radice.length).split("/").filter(Boolean); // [id, azione?]
    const chiaveForzata = `${r.method} ${resto.at(-1) ?? "elenco"}`;
    const forzato = forzati.get(chiaveForzata);
    if (forzato) {
      forzati.delete(chiaveForzata);
      return problema(forzato, "errore_forzato");
    }

    // Elenco e creazione
    if (resto.length === 0) {
      if (r.method === "GET") {
        if (opz.elencoInErrore) return problema(opz.elencoInErrore, "errore");
        const stati = url.searchParams.get("status");
        const cursore = url.searchParams.get("cursor");
        let items = conti.filter((a) => !stati || a.status === stati);
        let next: string | null = null;
        if (opz.paginaDa) {
          const da = cursore ? Number(cursore) : 0;
          next = da + opz.paginaDa < items.length ? String(da + opz.paginaDa) : null;
          items = items.slice(da, da + opz.paginaDa);
        }
        return json(200, { items, next_cursor: next, as_of: ISO });
      }
      if (r.method === "POST") {
        const c = corpo as { username: string; display_name: string; role_code: Account["role_code"]; site_ids: string[] };
        if (attoreA && c.role_code === "direzione") return problema(403, "ruolo_non_consentito");
        if (!/^[a-z0-9][a-z0-9._-]{2,63}$/.test(c.username)) {
          return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "username", code: "value_error" }] });
        }
        if (conti.some((a) => a.username === c.username)) return problema(409, "conflitto");
        const nuovo = acc(idAccount(conti.length + 5), c.username, c.display_name, c.role_code, "in_attesa", c.site_ids, 1);
        conti.push(nuovo);
        return json(201, { account: nuovo, password_temporanea: PWD_TEMP, temp_expires_at: "2026-12-13T09:00:00Z" });
      }
    }

    const a = conti.find((x) => x.id === resto[0]);
    if (!a) return problema(404, "non_trovato");
    const azione = resto[1];
    if (r.method === "GET" && !azione) return json(200, a);

    // Permessi e deleghe: solo la Direzione
    if (azione === "permissions" || azione === "permission-exceptions" || azione === "delegations") {
      if (attoreA) return problema(403, "ruolo_non_consentito");
      if (r.method === "GET") return json(200, vista(a));
      const p = stato(a.id);
      if (ifMatch === null) return problema(428, "precondizione_richiesta");
      if (ifMatch !== `"${p.version}"`) return problema(412, "versione_diversa");
      if (a.id === IO) return problema(403, "auto_escalation");
      if (azione === "permission-exceptions") {
        const voci = (corpo as { exceptions: Vista["exceptions"] }).exceptions;
        for (const v of voci) {
          const b = baseline(a.role_code).find((x) => x.permission_key === v.permission_key);
          if (v.effect !== "deny" || !b || b.value === "-") {
            return v.effect === "deny"
              ? json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "permission_key", code: "deny_non_ammesso" }] })
              : problema(403, "eccezione_non_ammessa");
          }
        }
        permessi.set(a.id, { ...p, version: p.version + 1, exceptions: voci.map((v) => ({ ...v, site_id: v.site_id ?? null, effective_from: ISO })) });
      } else {
        const voci = (corpo as { delegations: { kind: "gdpr" | "configurazione"; site_id: string }[] }).delegations;
        if (a.role_code !== "amministrativo") return problema(403, "bersaglio_non_ammesso");
        const prima = p.delegations;
        permessi.set(a.id, {
          ...p,
          version: p.version + 1,
          delegations: voci.map((v) => prima.find((d) => d.kind === v.kind && d.site_id === v.site_id) ?? { ...v, granted_at: ISO }),
        });
      }
      return json(200, vista(a));
    }

    // Sessioni e dispositivi di un altro account: nessun If-Match (UI-ADM-03)
    if (azione === "sessions") {
      const lista = sessioni.get(a.id) ?? [];
      if (r.method === "GET") return json(200, { items: lista, truncated: opz.troncato ?? false });
      if (resto[2] === "revoke-all") {
        sessioni.set(a.id, []);
        return json(200, { revoked: lista.length });
      }
      const k = lista.findIndex((x) => x.id === resto[2]);
      if (k < 0) return problema(404, "non_trovato");
      lista.splice(k, 1);
      return new Response(null, { status: 204 });
    }
    if (azione === "devices") {
      if (a.role_code !== "operatore") return problema(404, "non_trovato");
      const lista = dispositivi.get(a.id) ?? [];
      if (r.method === "GET") return json(200, { items: lista, truncated: opz.troncato ?? false });
      const d = lista.find((x) => x.id === resto[2]);
      if (!d) return problema(404, "non_trovato");
      if (resto[3] === "revoke") {
        d.revoked_at ??= ISO;
        d.revoked_reason ??= "admin";
      } else {
        const c = corpo as { reason_code?: string; unsynced_risk_acknowledged?: boolean };
        if (c.unsynced_risk_acknowledged !== true) return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "unsynced_risk_acknowledged", code: "literal_error" }] });
        d.revoked_at ??= ISO;
        d.revoked_reason ??= "admin";
        d.wipe = { ...NESSUN_WIPE, status: "richiesto", requested_at: ISO };
      }
      return json(200, d);
    }

    // Azioni sull'account: If-Match obbligatorio
    if (r.method !== "GET") {
      if (ifMatch === null) return problema(428, "precondizione_richiesta");
      if (ifMatch !== `"${a.version}"`) return problema(412, "versione_diversa");
    }
    const aggiorna = (cambi: Partial<Account>) => { Object.assign(a, cambi, { version: a.version + 1 }); return a; };
    if (r.method === "PATCH") {
      if (a.status === "disattivato") return problema(409, "transizione_non_valida");
      const c = corpo as { display_name?: string; site_ids?: string[] };
      return json(200, aggiorna({ ...(c.display_name ? { display_name: c.display_name } : {}), ...(c.site_ids ? { site_ids: c.site_ids } : {}) }));
    }
    if (azione === "suspend") {
      if (a.status !== "attivo" && a.status !== "in_attesa") return problema(409, "transizione_non_valida");
      return json(200, { account: aggiorna({ status: "sospeso" }), impatti: [] });
    }
    if (azione === "reactivate") {
      if (a.status !== "sospeso") return problema(409, "transizione_non_valida");
      return json(200, { account: aggiorna({ status: "attivo" }), impatti: [] });
    }
    if (azione === "deactivate") {
      if (a.status === "disattivato") return problema(409, "transizione_non_valida");
      return json(200, { account: aggiorna({ status: "disattivato" }), impatti: [] });
    }
    if (azione === "reset-password") {
      return json(200, { account: aggiorna({}), password_temporanea: PWD_TEMP, temp_expires_at: "2026-12-13T09:00:00Z" });
    }
    if (azione === "reset-totp") {
      if (!totp.has(a.id)) return problema(409, "totp_non_attivo");
      totp.delete(a.id);
      return json(200, aggiorna({}));
    }
    if (azione === "restrict") {
      if (attoreA) return problema(403, "ruolo_non_consentito");
      aggiorna({ status: "sospeso" });
      return json(200, { account_id: a.id, applied: true, privacy_state: "limitato", status: "sospeso", version: a.version });
    }
    return problema(404, "non_trovato");
  });
  const client = creaClient("http://api.prova", fetchFinto);
  return { ...base, fetchFinto, client, registro, conti, forzati, permessi, sessioni, dispositivi, chiamateA: (metodo: string, percorso: string) => registro.filter((c) => c.metodo === metodo && c.percorso === percorso) };
}
