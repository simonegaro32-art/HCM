// Modello del modulo «Nuova richiesta» (UI-REQ-03): stato del modulo, controlli locali (solo comodita: il server e
// autoritativo e rifiuta comunque) e conversione nel corpo di `POST S/requests`. La sede non e mai nel corpo (DEC-93).
import type { CreaRichiesta, NuovaRiga } from "./api";
import { daOraLocale } from "../trasferimenti/ora";

export const MAX_RIGHE = 20;
export const MAX_EXTRA = 10;
export const MAX_DURATA_MIN = 1440;
export const GRIGLIA_MIN = 15;

export interface BozzaPosto { k: number; qualifica: string; quanti: string }
export interface BozzaRiga {
  k: number;
  servizio: string;
  durata: string; // minuti, come scritti
  durataCatalogo: string; // minuti proposti dal catalogo: se non cambia la durata non parte nel corpo
  posti: BozzaPosto[];
  attrezzature: string[];
  tipo: "singola" | "ricorrente";
  data: string;
  giorni: number[];
  inizio: string;
  fineModo: "data" | "conteggio";
  fine: string;
  conteggio: string;
  da: string;
  a: string;
  modo: "inizio" | "servizio";
}
export interface BozzaRichiesta { paziente: string; priorita: "ordinaria" | "urgente"; scadenza: string; righe: BozzaRiga[] }

export const rigaVuota = (k: number): BozzaRiga => ({
  k, servizio: "", durata: "", durataCatalogo: "", posti: [], attrezzature: [], tipo: "singola", data: "", giorni: [], inizio: "",
  fineModo: "data", fine: "", conteggio: "", da: "08:00", a: "12:00", modo: "inizio",
});
export const bozzaVuota = (): BozzaRichiesta => ({ paziente: "", priorita: "ordinaria", scadenza: "", righe: [rigaVuota(1)] });

const ORA = /^([01]\d|2[0-3]):([0-5]\d)$/;
/** Minuti dalla mezzanotte di «HH:MM» sulla griglia di 15 minuti; «24:00» vale solo come fine. */
export function minutiOra(testo: string, comeFine: boolean): number | null {
  if (comeFine && testo === "24:00") return 1440;
  const m = ORA.exec(testo);
  if (!m) return null;
  const min = Number(m[1]) * 60 + Number(m[2]);
  return min % GRIGLIA_MIN === 0 ? min : null;
}
export const minutiDa = (secondi: number) => String(Math.max(1, Math.round(secondi / 60)));

export type Errori = Record<string, string>;
const DATA = /^\d{4}-\d{2}-\d{2}$/;
const intero = (t: string) => (/^\d+$/.test(t.trim()) ? Number(t.trim()) : null);
/** Chiave di un errore: «r<k>.campo» per le righe, «scadenza», «paziente». */
export const chiaveErrore = (k: number, campo: string) => `r${k}.${campo}`;

export type Esito = { ok: true; corpo: CreaRichiesta } | { ok: false; errori: Errori };

export function costruisciCorpo(b: BozzaRichiesta, fuso: string): Esito {
  const err: Errori = {};
  if (!b.paziente) err["paziente"] = "Scegli il paziente.";
  let scadenza: string | null = null;
  if (b.scadenza) {
    const o = daOraLocale(b.scadenza, fuso);
    if (o.tipo === "ok") scadenza = o.iso;
    else err["scadenza"] = o.motivo === "inesistente" ? "Questa ora non esiste nel giorno scelto (cambio dell'ora legale)." : "Scrivi data e ora della scadenza.";
  }
  if (b.righe.length === 0) err["righe"] = "Aggiungi almeno una prestazione.";
  const righe: NuovaRiga[] = [];
  for (const r of b.righe) {
    const e = (c: string, t: string) => { err[chiaveErrore(r.k, c)] = t; };
    if (!r.servizio) e("servizio", "Scegli la prestazione.");
    const durata = intero(r.durata);
    if (durata === null || durata < 1 || durata > MAX_DURATA_MIN) e("durata", `La durata va da 1 a ${MAX_DURATA_MIN} minuti, in numeri interi.`);
    const da = minutiOra(r.da, false);
    const a = minutiOra(r.a, true);
    if (da === null) e("da", "L'inizio della finestra va scritto come HH:MM, ogni 15 minuti (per esempio 08:15).");
    if (a === null) e("a", "La fine della finestra va scritta come HH:MM, ogni 15 minuti (24:00 per fine giornata).");
    if (da !== null && a !== null) {
      if (a <= da) e("a", "La fine della finestra deve essere dopo l'inizio.");
      else if (r.modo === "servizio" && durata !== null && a - da < durata) e("a", "In modalità «tutta la prestazione nella finestra» la finestra deve durare almeno quanto la prestazione.");
    }
    const posti = r.posti.flatMap((p) => {
      const n = intero(p.quanti);
      if (!p.qualifica || n === null || n < 1 || n > MAX_EXTRA) { e("posti", `Ogni posto in più ha una qualifica e un numero da 1 a ${MAX_EXTRA}.`); return []; }
      return [{ qualification_id: p.qualifica, count: n }];
    });
    // il server rifiuta una qualifica ripetuta negli extra: si aumenta il numero di posti
    if (new Set(posti.map((x) => x.qualification_id)).size !== posti.length) e("posti", "Ogni qualifica una sola volta: aumenta il numero di posti.");
    let ricorrenza: NuovaRiga["recurrence"] = null;
    let data: string | null = null;
    if (r.tipo === "singola") {
      if (!DATA.test(r.data)) e("data", "Scrivi la data della prestazione.");
      else data = r.data;
    } else {
      if (r.giorni.length === 0) e("giorni", "Scegli almeno un giorno della settimana.");
      if (!DATA.test(r.inizio)) e("inizio", "Scrivi la data di inizio.");
      let fine: string | null = null;
      let conteggio: number | null = null;
      if (r.fineModo === "data") {
        if (!DATA.test(r.fine)) e("fine", "Scrivi la data di fine.");
        else if (DATA.test(r.inizio) && r.fine < r.inizio) e("fine", "La data di fine è prima della data di inizio.");
        else fine = r.fine;
      } else {
        conteggio = intero(r.conteggio);
        if (conteggio === null || conteggio < 1 || conteggio > 200) { e("conteggio", "Il numero di occorrenze va da 1 a 200."); conteggio = null; }
      }
      if (r.giorni.length && DATA.test(r.inizio) && (fine || conteggio)) {
        ricorrenza = { weekdays: r.giorni.slice().sort((x, y) => x - y), start_date: r.inizio, end_date: fine, occurrence_count: conteggio };
      }
    }
    if (!Object.keys(err).some((k) => k.startsWith(`r${r.k}.`)) && !err["righe"]) {
      const riga: NuovaRiga = {
        service_id: r.servizio,
        window: { start: r.da, end: r.a, mode: r.modo },
        // ordinati per id come fa il server per l'impronta: togliere e rimettere una voce non cambia la chiave idempotente
        extra_roles: posti.slice().sort((x, y) => (x.qualification_id < y.qualification_id ? -1 : x.qualification_id > y.qualification_id ? 1 : 0)),
        extra_equipment: r.attrezzature.slice().sort().map((id) => ({ equipment_type_id: id })),
        ...(r.tipo === "singola" ? { requested_date: data } : { recurrence: ricorrenza }),
        ...(r.durata.trim() !== r.durataCatalogo && durata !== null ? { authorized_duration_s: durata * 60 } : {}),
      };
      righe.push(riga);
    }
  }
  if (Object.keys(err).length) return { ok: false, errori: err };
  return { ok: true, corpo: { patient_id: b.paziente, priority: b.priorita, ...(scadenza ? { deadline: scadenza } : {}), lines: righe } };
}

/** Da un istante al valore di un campo datetime-local («AAAA-MM-GGTHH:MM») nel fuso della sede. */
export function aOraLocale(iso: string, fuso: string): string {
  const v: Record<string, string> = {};
  for (const p of new Intl.DateTimeFormat("en-CA", { timeZone: fuso, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(iso))) if (p.type !== "literal") v[p.type] = p.value;
  return `${v["year"]}-${v["month"]}-${v["day"]}T${v["hour"]}:${v["minute"]}`;
}
