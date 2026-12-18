// Server finto dei pazienti (W-REQ-001): risponde come il contratto OpenAPI (If-Match = version, 412/428, 422, 403, 404
// uniforme, omonimi, domicilio versionato, geocodifica finta) e registra le chiamate. Dati sintetici inventati, nessuna rete.
import { vi } from "vitest";
import { json, problema, sedeA, TENANT } from "./servitore";

export const ADESSO = "2026-12-14T09:00:00Z";
export const P1 = "c0000000-0000-4000-8000-000000000001";
export const P2 = "c0000000-0000-4000-8000-000000000002";
export const P3 = "c0000000-0000-4000-8000-000000000003";
const ATTORE = "22222222-2222-4222-8222-222222222222";

interface Coord { east: number; north: number }
export interface Dom { id: string; street: string; civic: string; city: string; postal_code: string | null; coordinates: Coord | null; geocode_quality: string | null; contact_name: string | null; contact_phone: string | null; floor: string | null; lift: boolean | null; parking: string | null; intercom: string | null; access_notes: string | null; effective_from: string; superseded_at: string | null; current: boolean; created_by: string }
interface Pz { id: string; first_name: string; last_name: string; phone: string; version: number; created_at: string; storico: Dom[] }

export interface OpzioniPazienti {
  vuoto?: boolean;
  senzaPermesso?: boolean;
  /** Dimensione della pagina (per provare il cursore). */
  pagina?: number;
  forza?: Record<string, () => Response>;
}

const dom = (id: string, via: string, attuale: boolean, da: string, a: string | null): Dom => ({
  id, street: via, civic: "5", city: "Cittaprova", postal_code: "00100", coordinates: { east: 100.5, north: 10.5 }, geocode_quality: "manuale",
  contact_name: null, contact_phone: null, floor: "2", lift: true, parking: null, intercom: "Rossi", access_notes: "Suonare due volte", effective_from: da, superseded_at: a, current: attuale, created_by: ATTORE,
});

export function creaServitorePazienti(opz: OpzioniPazienti = {}) {
  const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/patients`;
  const pazienti: Pz[] = opz.vuoto ? [] : [
    { id: P1, first_name: "Giulia", last_name: "Bianchi", phone: "3331112222", version: 2, created_at: ADESSO, storico: [dom("d0000000-0000-4000-8000-000000000001", "Via Vecchia", false, "2026-11-01T09:00:00Z", "2026-12-01T09:00:00Z"), dom("d0000000-0000-4000-8000-000000000002", "Via Nuova", true, "2026-12-01T09:00:00Z", null)] },
    { id: P2, first_name: "Marco", last_name: "Verdi", phone: "3334445555", version: 1, created_at: ADESSO, storico: [] },
    { id: P3, first_name: "Anna", last_name: "Neri", phone: "3336667777", version: 1, created_at: ADESSO, storico: [] },
  ];
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown>; query: string }[] = [];
  const corrente = (p: Pz) => p.storico.find((d) => d.current) ?? null;
  const omonimi = (p: Pz) => pazienti.filter((x) => x.id !== p.id && x.first_name.toLowerCase() === p.first_name.toLowerCase() && x.last_name.toLowerCase() === p.last_name.toLowerCase()).map((x) => x.id);
  const riga = (p: Pz) => ({ id: p.id, first_name: p.first_name, last_name: p.last_name, phone: p.phone, version: p.version });
  const dettaglio = (p: Pz) => ({ ...riga(p), created_at: p.created_at, address: corrente(p), homonym_ids: omonimi(p) });
  const versione = (r: Request) => { const h = r.headers.get("if-match"); return h === null ? ("manca" as const) : Number(h.replace(/"/g, "")); };
  const non422 = (campo: string) => json(422, { type: "urn:hcm:errore:richiesta_non_valida", title: "Richiesta non valida", status: 422, code: "richiesta_non_valida", field_errors: [{ field: campo, code: "valore_non_valido" }] });
  let n = 0;

  function applica(p: Pz, a: Record<string, unknown>) {
    const c = corrente(p);
    const nuovo = { ...a } as Record<string, unknown>;
    const uguale = c && Object.keys(a).every((k) => JSON.stringify((c as unknown as Record<string, unknown>)[k] ?? null) === JSON.stringify(a[k] ?? null));
    if (uguale) return;
    if (c) { c.current = false; c.superseded_at = ADESSO; }
    n += 1;
    p.storico.push({ ...dom(`d0000000-0000-4000-8000-00000000${String(10 + n).padStart(4, "0")}`, "", true, ADESSO, null), street: "", civic: "", city: "", postal_code: null, coordinates: null, geocode_quality: null, floor: null, lift: null, intercom: null, access_notes: null, ...nuovo } as Dom);
  }

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const percorso = url.pathname;
    const corpo = ["POST", "PATCH"].includes(r.method) ? ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), query: url.search, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    const forzata = opz.forza?.[chiave];
    if (forzata) return forzata();
    if (opz.senzaPermesso && percorso.startsWith(base)) return problema(403, "permesso_negato");

    if (chiave === `POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/addresses/geocode`) {
      const c = corpo as { street: string; civic: string; city: string; postal_code?: string | null };
      return json(200, {
        provider: "finto", synthetic: true,
        candidates: [
          { street: c.street, civic: c.civic, city: c.city, postal_code: c.postal_code ?? null, coordinates: { east: 100.25, north: 10.75 }, geocode_quality: "alta" },
          { street: c.street, civic: c.civic, city: c.city, postal_code: c.postal_code ?? null, coordinates: { east: 100.8, north: 10.2 }, geocode_quality: "media" },
        ],
      });
    }
    if (!percorso.startsWith(base)) return problema(404, "non_trovato");

    if (chiave === `GET ${base}`) {
      const q = (url.searchParams.get("q") ?? "").toLowerCase().split(/\s+/).filter(Boolean);
      const lista = pazienti
        .filter((p) => q.every((w) => `${p.first_name} ${p.last_name} ${p.phone}`.toLowerCase().includes(w)))
        .sort((a, b) => a.last_name.localeCompare(b.last_name) || a.id.localeCompare(b.id));
      const cur = url.searchParams.get("cursor");
      const da = cur ? lista.findIndex((p) => p.id === cur) + 1 : 0;
      const dim = opz.pagina ?? 100;
      const fetta = lista.slice(da, da + dim);
      return json(200, { items: fetta.map(riga), next_cursor: da + dim < lista.length ? fetta.at(-1)!.id : null, as_of: ADESSO });
    }
    if (chiave === `POST ${base}`) {
      const c = corpo as { first_name: string; last_name: string; phone: string; address?: Record<string, unknown> | null };
      if (!c.first_name?.trim()) return non422("body.first_name");
      n += 1;
      const nuovo: Pz = { id: `c0000000-0000-4000-8000-0000000001${n}0`, first_name: c.first_name, last_name: c.last_name, phone: c.phone, version: 1, created_at: ADESSO, storico: [] };
      pazienti.push(nuovo);
      if (c.address) applica(nuovo, c.address);
      return json(201, dettaglio(nuovo));
    }
    const m = /^\/([^/]+)(\/addresses)?$/.exec(percorso.slice(base.length));
    const p = m ? pazienti.find((x) => x.id === m[1]) : undefined;
    if (!m || !p) return problema(404, "paziente_non_disponibile");
    if (r.method === "GET" && m[2]) return json(200, { items: p.storico.slice() });
    if (r.method === "GET") return json(200, dettaglio(p));
    if (r.method === "PATCH" && !m[2]) {
      const ver = versione(r);
      if (ver === "manca") return problema(428, "if_match_mancante");
      if (ver !== p.version) return problema(412, "versione_diversa");
      const c = corpo as { first_name?: string; last_name?: string; phone?: string; address?: Record<string, unknown> | null };
      if (c.first_name !== undefined && !c.first_name.trim()) return non422("body.first_name");
      if (c.first_name) p.first_name = c.first_name;
      if (c.last_name) p.last_name = c.last_name;
      if (c.phone) p.phone = c.phone;
      if (c.address) applica(p, c.address);
      p.version += 1;
      return json(200, dettaglio(p));
    }
    return problema(404, "non_trovato");
  });

  return { fetchFinto, chiamate, pazienti };
}
