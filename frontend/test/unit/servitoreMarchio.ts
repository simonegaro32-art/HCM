// Server finto del marchio (W-CFG-005): risponde come il contratto (If-Match = version, 412/428, 422, 403, ETag del logo).
import { vi } from "vitest";
import { creaHub } from "./servitoreHub";
import { json, problema, TENANT } from "./servitore";

export const REGISTRO = "Azienda Prova";
/** PNG minimo (1×1): per i test basta che siano byte distinguibili. */
export const PNG_A = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 1, 2, 3]);
export const PNG_B = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, 9, 9, 9, 9]);

export interface OpzioniMarchio {
  nome?: string | null;
  logo?: Uint8Array | null;
  /** Scrittura negata (403) per tutti. */
  sola?: boolean;
  /** Codice 422 forzato sul PUT del logo. */
  rifiutaLogo?: string;
  /** Risposte forzate per una chiave «METODO percorso». */
  forza?: Record<string, () => Response>;
}

const hash = (b: Uint8Array) => Array.from(b).map((x) => x.toString(16).padStart(2, "0")).join("");

export function creaServitoreMarchio(opz: OpzioniMarchio = {}) {
  const hub = creaHub();
  const base = `/api/v1/tenants/${TENANT}/branding`;
  const st = { nome: opz.nome ?? null, logo: opz.logo ?? null, version: opz.nome || opz.logo ? 1 : 0 };
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: unknown; tipo?: string | null; byte?: number }[] = [];
  const marchio = () => ({
    display_name: st.nome ?? REGISTRO, registry_name: REGISTRO, name_is_custom: st.nome !== null,
    has_logo: st.logo !== null, logo_sha256: st.logo ? hash(st.logo) : null, logo_url: st.logo ? base : null, version: st.version,
  });
  const ok = () => new Response(JSON.stringify(marchio()), { status: 200, headers: { "Content-Type": "application/json", ETag: `"${st.version}"` } });

  /** Ritorna una risposta se il percorso e del marchio, altrimenti undefined (per comporre con altri server finti). */
  async function gestisci(r: Request): Promise<Response | undefined> {
    const percorso = new URL(r.url).pathname;
    if (percorso !== base && percorso !== `${base}/logo`) return undefined;
    const chiave = `${r.method} ${percorso}`;
    const letto = r.method === "PUT" ? new Uint8Array(await r.clone().arrayBuffer()) : undefined;
    const corpo = r.method === "PATCH" ? await r.clone().json().catch(() => undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), ...(corpo ? { corpo } : {}), ...(letto ? { tipo: r.headers.get("content-type"), byte: letto.length } : {}) });
    const forzata = opz.forza?.[chiave];
    if (forzata) return forzata();
    if (r.method === "GET" && percorso === base) return ok();
    if (r.method === "GET") {
      if (!st.logo) return problema(404, "logo_assente");
      return new Response(st.logo as BodyInit, { status: 200, headers: { "Content-Type": "image/png", ETag: `"${hash(st.logo)}"` } });
    }
    if (opz.sola) return problema(403, "permesso_negato");
    const h = r.headers.get("if-match");
    if (h === null) return problema(428, "if_match_richiesto");
    if (Number(h.replace(/"/g, "")) !== st.version) return problema(412, "versione_diversa");
    if (r.method === "PATCH") {
      const n = (corpo as { display_name: string | null }).display_name;
      if (n !== null && (n.length < 1 || n.length > 120)) return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "display_name", code: "lunghezza" }] });
      if (n !== st.nome) { st.nome = n; st.version += 1; }
      return ok();
    }
    if (r.method === "PUT") {
      if (opz.rifiutaLogo) return json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "logo", code: opz.rifiutaLogo }] });
      st.logo = letto ?? null;
      st.version += 1;
      return ok();
    }
    if (r.method === "DELETE") {
      if (st.logo) { st.logo = null; st.version += 1; }
      return ok();
    }
    return problema(405, "metodo");
  }

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    return (await gestisci(r)) ?? (await hub.risposta(r)) ?? problema(404, "non_trovato");
  });
  return { fetchFinto, gestisci, stato: st, chiamate };
}

/** Sostituisce createObjectURL/revokeObjectURL (jsdom non li ha) e ricorda quali URL sono vivi. */
export function fingiOggettiUrl() {
  const vivi = new Set<string>();
  const revocati: string[] = [];
  let n = 0;
  const creati: string[] = [];
  URL.createObjectURL = vi.fn(() => { const u = `blob:logo-${++n}`; vivi.add(u); creati.push(u); return u; });
  URL.revokeObjectURL = vi.fn((u: string) => { vivi.delete(u); revocati.push(u); });
  return { vivi, revocati, creati };
}
