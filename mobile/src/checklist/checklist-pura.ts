/**
 * Checklist giornaliera delle attrezzature nell'app (W-REQ-005, CA-REQ-005-01, D18, DEC-85). Logica pura, senza
 * moduli nativi: lettura di `GET /me/checklists/daily` e spunta `POST /me/checklists/{id}/events`.
 *
 * - La spunta porta un `client_event_id` generato una volta per tentativo: ripetere lo STESSO invio dopo un errore
 *   di rete non crea un doppione (il server risponde lo stesso esito). Dopo un esito, il prossimo tocco e un fatto
 *   nuovo con un id nuovo.
 * - La `revision` della voce vista sul telefono va al server: se nel frattempo e cambiata (409 `voce_cambiata`) si
 *   rilegge la checklist e non si sovrascrive nulla.
 * - In M05 la spunta richiede la rete: senza rete il telefono lo dice e non finge che sia partita. La coda offline
 *   delle spunte arriva con l'esecuzione delle visite (M08, REQ-APP-005).
 * Nessun dato personale nei messaggi: solo il nome del tipo di dotazione, che e un dato del catalogo aziendale.
 */

export type StatoVoce = "non_controllato" | "disponibile" | "non_disponibile";
export type Spunta = "disponibile" | "non_disponibile";

export interface VoceMia {
  item_id: string;
  equipment_type_id: string;
  label: string;
  origins: string[];
  status: StatoVoce;
  last_checked_at: string | null;
  revision: number;
}
export interface ChecklistMia {
  checklist_id: string;
  site_id: string;
  site_name: string;
  service_date: string;
  items: VoceMia[];
}
export interface ChecklistDelGiorno {
  service_date: string;
  checklists: ChecklistMia[];
}

export type EsitoLettura = { tipo: "ok"; dati: ChecklistDelGiorno } | { tipo: "rete" } | { tipo: "errore"; stato: number };
export type EsitoSpunta =
  | { tipo: "ok"; voce: VoceMia; mancanza: boolean }
  | { tipo: "rete" }
  | { tipo: "cambiata" } // 409 voce_cambiata o voce_non_pertinente: si rilegge
  | { tipo: "errore"; stato: number };

type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

const STATI = new Set<StatoVoce>(["non_controllato", "disponibile", "non_disponibile"]);

function voceValida(v: unknown): v is VoceMia {
  if (typeof v !== "object" || v === null) return false;
  const x = v as Record<string, unknown>;
  return (
    typeof x["item_id"] === "string" &&
    typeof x["equipment_type_id"] === "string" &&
    typeof x["label"] === "string" &&
    Array.isArray(x["origins"]) &&
    STATI.has(x["status"] as StatoVoce) &&
    (x["last_checked_at"] === null || typeof x["last_checked_at"] === "string") &&
    typeof x["revision"] === "number"
  );
}

/** Controlla la forma della risposta: un campo inatteso non deve diventare uno stato mostrato come vero. */
export function leggiRisposta(corpo: unknown): ChecklistDelGiorno | null {
  if (typeof corpo !== "object" || corpo === null) return null;
  const c = corpo as Record<string, unknown>;
  if (typeof c["service_date"] !== "string" || !Array.isArray(c["checklists"])) return null;
  const elenco: ChecklistMia[] = [];
  for (const k of c["checklists"] as unknown[]) {
    if (typeof k !== "object" || k === null) return null;
    const x = k as Record<string, unknown>;
    if (typeof x["checklist_id"] !== "string" || typeof x["site_name"] !== "string" || !Array.isArray(x["items"])) return null;
    if (!(x["items"] as unknown[]).every(voceValida)) return null;
    elenco.push(x as unknown as ChecklistMia);
  }
  return { service_date: c["service_date"], checklists: elenco };
}

export async function leggiChecklist(fetch: Fetch, baseUrl: string, giorno?: string): Promise<EsitoLettura> {
  const query = giorno ? `?service_date=${encodeURIComponent(giorno)}` : "";
  let r: Response;
  try {
    r = await fetch(`${baseUrl}/api/v1/me/checklists/daily${query}`, { headers: { "X-HCM-Client": "android" } });
  } catch {
    return { tipo: "rete" };
  }
  if (!r.ok) return { tipo: "errore", stato: r.status };
  const dati = leggiRisposta(await r.json().catch(() => null));
  return dati === null ? { tipo: "errore", stato: r.status } : { tipo: "ok", dati };
}

export async function inviaSpunta(
  fetch: Fetch,
  baseUrl: string,
  checklistId: string,
  voce: VoceMia,
  stato: Spunta,
  clientEventId: string,
): Promise<EsitoSpunta> {
  let r: Response;
  try {
    r = await fetch(`${baseUrl}/api/v1/me/checklists/${encodeURIComponent(checklistId)}/events`, {
      method: "POST",
      headers: { "content-type": "application/json", "X-HCM-Client": "android" },
      body: JSON.stringify({ item_id: voce.item_id, status: stato, item_revision: voce.revision, client_event_id: clientEventId }),
    });
  } catch {
    return { tipo: "rete" };
  }
  if (r.status === 409) {
    const corpo = (await r.json().catch(() => ({}))) as { code?: unknown };
    if (corpo.code === "voce_cambiata" || corpo.code === "voce_non_pertinente") return { tipo: "cambiata" };
    return { tipo: "errore", stato: 409 };
  }
  if (!r.ok) return { tipo: "errore", stato: r.status };
  const corpo = (await r.json().catch(() => null)) as { item?: unknown; shortage?: unknown } | null;
  if (corpo === null || !voceValida(corpo.item) || typeof corpo.shortage !== "boolean") return { tipo: "errore", stato: r.status };
  return { tipo: "ok", voce: corpo.item, mancanza: corpo.shortage };
}

/** Stato a parole (mai solo col colore, hcm-design §5). */
export function testoStato(s: StatoVoce): string {
  return s === "disponibile" ? "Ce l'ho" : s === "non_disponibile" ? "Manca" : "Da controllare";
}

export function riepilogo(voci: VoceMia[]): string {
  const da = voci.filter((v) => v.status === "non_controllato").length;
  const mancano = voci.filter((v) => v.status === "non_disponibile").length;
  if (voci.length === 0) return "Oggi non hai attrezzature da controllare.";
  const parti = [da === 0 ? "Tutto controllato" : `Da controllare: ${da}`];
  if (mancano > 0) parti.push(`mancanti: ${mancano} (segnalate in sede)`);
  return parti.join(", ") + ".";
}

export function testoEsitoSpunta(e: Exclude<EsitoSpunta, { tipo: "ok" }>): string {
  switch (e.tipo) {
    case "rete":
      return "Senza rete la spunta non è partita: riprova quando c'è connessione.";
    case "cambiata":
      return "La checklist è cambiata nel frattempo: l'abbiamo ricaricata, controlla e riprova.";
    default:
      return e.stato === 422 ? "Questa checklist non si può più spuntare (giorno passato)." : "Spunta non riuscita. Riprova.";
  }
}
