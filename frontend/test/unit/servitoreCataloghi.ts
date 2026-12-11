// Server finto dei cataloghi (W-CFG-007): risponde come il contratto OpenAPI (If-Match = version, 412/428, 409, 422, 403).
import { vi } from "vitest";
import { json, problema, TENANT } from "./servitore";

export const ID = {
  inf: "a0000000-0000-4000-8000-000000000001",
  oss: "a0000000-0000-4000-8000-000000000002",
  carr: "b0000000-0000-4000-8000-000000000001",
  sol: "b0000000-0000-4000-8000-000000000002",
  med: "c0000000-0000-4000-8000-000000000001",
};
const ATTORE = "22222222-2222-4222-8222-222222222222";
const T0 = "2026-12-01T09:00:00Z";

type Voce = { id: string; code: string; label: string; active: boolean; version: number; used_by: { id: string; code: string; name: string; active: boolean }[] };
type Rev = { id: string; revision_no: number; duration_s: number; effective_at: string; actor_account_id: string; roles: { qualification_id: string; code: string; label: string; count: number }[]; equipment: { equipment_type_id: string; code: string; label: string; role_qualification_id: string | null }[] };
type Prest = { id: string; code: string; name: string; active: boolean; version: number; current_revision: Rev | null; revisions: Rev[]; events: unknown[] };

export interface OpzioniCataloghi {
  vuoto?: boolean;
  /** Risposte forzate per una chiave «METODO percorso» (sostituiscono la logica). */
  forza?: Record<string, () => Response>;
}

export function creaServitoreCataloghi(opz: OpzioniCataloghi = {}) {
  const radice = `/api/v1/tenants/${TENANT}`;
  const voci: Record<"qualifications" | "equipment-types", Voce[]> = opz.vuoto
    ? { qualifications: [], "equipment-types": [] }
    : {
        qualifications: [
          { id: ID.inf, code: "INF", label: "Infermiere", active: true, version: 1, used_by: [{ id: ID.med, code: "MED", name: "Medicazione", active: true }] },
          { id: ID.oss, code: "OSS", label: "Operatore socio-sanitario", active: true, version: 1, used_by: [] },
        ],
        "equipment-types": [
          { id: ID.carr, code: "CARR", label: "Carrozzina", active: true, version: 1, used_by: [] },
          { id: ID.sol, code: "SOL", label: "Sollevatore", active: false, version: 2, used_by: [] },
        ],
      };
  const rev1: Rev = {
    id: "d0000000-0000-4000-8000-000000000001", revision_no: 1, duration_s: 1800, effective_at: T0, actor_account_id: ATTORE,
    roles: [{ qualification_id: ID.inf, code: "INF", label: "Infermiere", count: 1 }], equipment: [],
  };
  const prest: Prest[] = opz.vuoto ? [] : [{ id: ID.med, code: "MED", name: "Medicazione", active: true, version: 2, current_revision: rev1, revisions: [rev1], events: [{ action: "creato", actor_account_id: ATTORE, created_at: T0, label_before: null, label_after: "Medicazione" }] }];
  const eventi = new Map<string, unknown[]>();
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown> }[] = [];
  const stato = { versioneCambiata: false };

  const dipendenze = (id: string) => prest.filter((p) => p.current_revision?.roles.some((r) => r.qualification_id === id) || p.current_revision?.equipment.some((e) => e.equipment_type_id === id)).map((p) => ({ id: p.id, code: p.code, name: p.name, active: p.active }));
  const vista = (v: Voce) => ({ ...v, used_by: dipendenze(v.id) });
  const versione = (r: Request) => {
    const h = r.headers.get("if-match");
    if (h === null) return "manca" as const;
    return Number(h.replace(/"/g, ""));
  };

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const percorso = new URL(r.url).pathname;
    const corpo = r.method === "POST" || r.method === "PATCH" ? ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    const forzata = opz.forza?.[chiave];
    if (forzata) return forzata();

    for (const tipo of ["qualifications", "equipment-types"] as const) {
      const base = `${radice}/${tipo}`;
      const lista = voci[tipo];
      if (chiave === `GET ${base}`) return json(200, { items: lista.map(vista) });
      if (chiave === `POST ${base}`) {
        const c = corpo as { code: string; label: string };
        if (lista.some((v) => v.code.toLowerCase() === c.code.toLowerCase())) return problema(409, "codice_esistente");
        const nuova: Voce = { id: `e0000000-0000-4000-8000-0000000000${lista.length + 10}`, code: c.code, label: c.label, active: true, version: 1, used_by: [] };
        lista.push(nuova);
        eventi.set(nuova.id, [{ action: "creato", actor_account_id: ATTORE, created_at: T0, label_before: null, label_after: c.label }]);
        return json(201, vista(nuova));
      }
      const m = percorso.startsWith(`${base}/`) ? lista.find((v) => v.id === percorso.slice(base.length + 1)) : undefined;
      if (m && r.method === "GET") return json(200, { ...vista(m), events: eventi.get(m.id) ?? [{ action: "creato", actor_account_id: ATTORE, created_at: T0, label_before: null, label_after: m.label }] });
      if (m && r.method === "PATCH") {
        const v = versione(r);
        if (v === "manca") return problema(428, "if_match_mancante");
        if (v !== m.version || stato.versioneCambiata) return problema(412, "versione_diversa");
        const c = corpo as { label?: string; active?: boolean };
        const ev = eventi.get(m.id) ?? [];
        if (c.label !== undefined && c.label !== m.label) { ev.push({ action: "rinominato", actor_account_id: ATTORE, created_at: "2026-12-05T10:00:00Z", label_before: m.label, label_after: c.label }); m.label = c.label; m.version += 1; }
        if (c.active !== undefined && c.active !== m.active) { ev.push({ action: c.active ? "riattivato" : "disattivato", actor_account_id: ATTORE, created_at: "2026-12-06T10:00:00Z", label_before: null, label_after: null }); m.active = c.active; m.version += 1; }
        eventi.set(m.id, ev);
        return json(200, vista(m));
      }
    }

    if (chiave === `GET ${radice}/services`) return json(200, { items: prest });
    const base = `${radice}/services`;
    if (chiave === `POST ${base}`) {
      const c = corpo as { code: string; name: string; revision: { duration_s: number; roles?: { qualification_id: string; count: number }[]; equipment?: { equipment_type_id: string; role_qualification_id?: string | null }[] } };
      if (prest.some((p) => p.code.toLowerCase() === c.code.toLowerCase())) return problema(409, "codice_esistente");
      const rev = costruisciRev(1, c.revision);
      if (typeof rev === "string") return json(422, { type: "about:blank", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "revision.roles", code: rev }] });
      const nuova: Prest = { id: `f0000000-0000-4000-8000-0000000000${prest.length + 10}`, code: c.code, name: c.name, active: true, version: 2, current_revision: rev, revisions: [rev], events: [{ action: "creato", actor_account_id: ATTORE, created_at: T0, label_before: null, label_after: c.name }] };
      prest.push(nuova);
      return json(201, nuova);
    }
    const p = percorso.startsWith(`${base}/`) ? prest.find((x) => x.id === percorso.slice(base.length + 1)) : undefined;
    if (p && r.method === "GET") return json(200, p);
    if (p && r.method === "PATCH") {
      const v = versione(r);
      if (v === "manca") return problema(428, "if_match_mancante");
      if (v !== p.version || stato.versioneCambiata) return problema(412, "versione_diversa");
      const c = corpo as { name?: string; active?: boolean; revision?: Parameters<typeof costruisciRev>[1] };
      if (c.revision) {
        const rev = costruisciRev(p.revisions.length + 1, c.revision);
        if (typeof rev === "string") return json(422, { type: "about:blank", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "revision.roles", code: rev }] });
        p.revisions.push(rev);
        p.current_revision = rev;
        p.events.push({ action: "nuova_revisione", actor_account_id: ATTORE, created_at: "2026-12-07T10:00:00Z", label_before: null, label_after: null });
        p.version += 1;
      }
      if (c.name !== undefined && c.name !== p.name) { p.events.push({ action: "rinominato", actor_account_id: ATTORE, created_at: "2026-12-05T10:00:00Z", label_before: p.name, label_after: c.name }); p.name = c.name; p.version += 1; }
      if (c.active !== undefined && c.active !== p.active) { p.active = c.active; p.version += 1; }
      return json(200, p);
    }
    return problema(404, "non_trovato");
  });

  function costruisciRev(n: number, b: { duration_s: number; roles?: { qualification_id: string; count: number }[]; equipment?: { equipment_type_id: string; role_qualification_id?: string | null }[] }): Rev | string {
    const roles: Rev["roles"] = [];
    for (const r of b.roles ?? []) {
      const q = voci.qualifications.find((v) => v.id === r.qualification_id);
      if (!q || !q.active) return "qualifica_non_disponibile";
      roles.push({ qualification_id: q.id, code: q.code, label: q.label, count: r.count });
    }
    const equipment: Rev["equipment"] = [];
    for (const e of b.equipment ?? []) {
      const t = voci["equipment-types"].find((v) => v.id === e.equipment_type_id);
      if (!t || !t.active) return "tipo_dotazione_non_disponibile";
      equipment.push({ equipment_type_id: t.id, code: t.code, label: t.label, role_qualification_id: e.role_qualification_id ?? null });
    }
    return { id: `d0000000-0000-4000-8000-0000000001${n}0`, revision_no: n, duration_s: b.duration_s, effective_at: "2026-12-07T10:00:00Z", actor_account_id: ATTORE, roles, equipment };
  }

  return { fetchFinto, chiamate, stato, voci, prest, chiamateA: (m: string, suffisso: string) => chiamate.filter((c) => c.metodo === m && c.percorso.endsWith(suffisso)) };
}
