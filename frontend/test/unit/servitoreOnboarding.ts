// Server finto dell'onboarding (W-CFG-010): risponde come il contratto (If-Match = version, 412/428, 409, 403, ETag).
import { creaHub } from "./servitoreHub";
import { vi } from "vitest";
import { problema, TENANT } from "./servitore";

const ORDINE = ["azienda", "sedi", "qualifiche", "operatori", "veicoli", "prestazioni", "turni", "parametri", "verifica"];
const REQUISITO: Record<string, string> = { sedi: "sedi_mancanti", qualifiche: "qualifica_mancante", operatori: "operatore_mancante", veicoli: "veicolo_mancante", prestazioni: "prestazione_mancante", parametri: "parametri_non_confermati" };

export interface OpzioniOnboarding {
  passo?: string;
  qualifica?: boolean;
  /** Minimi delle risorse (D19, DEC-86): operatore attivo con qualifica e veicolo attivo. Predefinito: presenti. */
  operatore?: boolean;
  veicolo?: boolean;
  prestazione?: boolean;
  confermati?: boolean;
  completato?: boolean;
  /** Chi legge non e autorizzato (403 su tutto). */
  negato?: boolean;
  /** La conferma dei parametri e solo della Direzione: con false risponde 403. */
  puoConfermare?: boolean;
}

export function creaServitoreOnboarding(opz: OpzioniOnboarding = {}) {
  const hub = creaHub();
  const base = `/api/v1/tenants/${TENANT}/onboarding`;
  const st = {
    passo: opz.passo ?? "azienda", qualifica: opz.qualifica ?? false, operatore: opz.operatore ?? true, veicolo: opz.veicolo ?? true, prestazione: opz.prestazione ?? false,
    confermati: opz.confermati ?? false, completato: opz.completato ?? false, version: opz.passo || opz.confermati ? 1 : 0,
  };
  const puoConfermare = opz.puoConfermare ?? true;
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: unknown }[] = [];
  const mancanti = () => [
    ...(st.qualifica ? [] : ["qualifica_mancante"]),
    ...(st.operatore ? [] : ["operatore_mancante"]),
    ...(st.veicolo ? [] : ["veicolo_mancante"]),
    ...(st.prestazione ? [] : ["prestazione_mancante"]),
    ...(st.confermati ? [] : ["parametri_non_confermati"]),
  ];
  const stato = () => {
    const m = mancanti();
    return {
      steps: ORDINE.map((k) => ({ key: k, available: true, required: k in REQUISITO, ready: !m.includes(REQUISITO[k] ?? "") })),
      current_step: st.passo, parameters_confirmed: st.confermati, parameters_confirmed_at: st.confermati ? "2026-12-12T10:00:00Z" : null,
      completed: st.completato, completed_at: st.completato ? "2026-12-12T10:05:00Z" : null,
      missing: st.completato ? [] : m, can_complete: !st.completato && m.length === 0,
      can_confirm_parameters: !st.completato && !st.confermati && puoConfermare, version: st.version,
    };
  };
  const ok = () => new Response(JSON.stringify(stato()), { status: 200, headers: { "Content-Type": "application/json", ETag: `"${st.version}"` } });

  async function gestisci(r: Request): Promise<Response | undefined> {
    const percorso = new URL(r.url).pathname;
    if (!percorso.startsWith(base)) return undefined;
    const corpo = r.method === "PUT" ? await r.clone().json().catch(() => undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), ...(corpo ? { corpo } : {}) });
    if (opz.negato) return problema(403, "permesso_negato");
    if (r.method === "GET" && percorso === base) return ok();
    const h = r.headers.get("if-match");
    if (h === null) return problema(428, "if_match_richiesto");
    if (percorso === `${base}/complete` && st.completato) return ok();
    if (st.completato) return problema(409, "onboarding_completato");
    if (Number(h.replace(/"/g, "")) !== st.version) return problema(412, "versione_diversa");
    if (r.method === "PUT" && percorso === `${base}/progress`) {
      const p = (corpo as { current_step: string }).current_step;
      if (p !== st.passo) { st.passo = p; st.version += 1; }
      return ok();
    }
    if (r.method === "POST" && percorso === `${base}/parameters/confirm`) {
      if (!puoConfermare) return problema(403, "ruolo_non_consentito");
      if (!st.confermati) { st.confermati = true; st.version += 1; }
      return ok();
    }
    if (r.method === "POST" && percorso === `${base}/complete`) {
      if (mancanti().length) return problema(409, "prerequisiti_mancanti");
      st.completato = true;
      st.version += 1;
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
