/**
 * Checklist giornaliera delle attrezzature nell'app (W-REQ-005, CA-REQ-005-01, D18, DEC-85). Logica pura, senza
 * moduli nativi: lettura di `GET /me/checklists/daily`, stati e testi. La spunta passa dalla coda (`lavoro/lavoro-pura.ts`,
 * DEC-151): si salva sul telefono e parte appena c'è rete; se due persone spuntano la stessa voce vale la più recente.
 * Nessun dato personale nei messaggi: solo il nome del tipo di dotazione, che e un dato del catalogo aziendale.
 */
import { chiama, type Fetch } from "../rete-pura";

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
  const x = await chiama(fetch, `${baseUrl}/api/v1/me/checklists/daily${query}`, { headers: { "X-HCM-Client": "android" } });
  if (x === null) return { tipo: "rete" };
  if (!x.r.ok) return { tipo: "errore", stato: x.r.status };
  const dati = leggiRisposta(x.corpo);
  return dati === null ? { tipo: "errore", stato: x.r.status } : { tipo: "ok", dati };
}

/** Stato a parole (mai solo col colore, hcm-design §5). */
export function testoStato(s: StatoVoce): string {
  return s === "disponibile" ? "Ce l'ho" : s === "non_disponibile" ? "Manca" : "Da controllare";
}

/** `inAttesa`: spunte ancora sul telefono; finché ce ne sono non si dice che la sede sa delle mancanze. */
export function riepilogo(voci: readonly VoceMia[], inAttesa = 0): string {
  const da = voci.filter((v) => v.status === "non_controllato").length;
  const mancano = voci.filter((v) => v.status === "non_disponibile").length;
  if (voci.length === 0) return "Oggi non hai attrezzature da controllare.";
  const parti = [da === 0 ? "Tutto controllato" : `Da controllare: ${da}`];
  if (mancano > 0) parti.push(`mancanti: ${mancano}${inAttesa === 0 ? " (segnalate in sede)" : ""}`);
  return parti.join(", ") + ".";
}
