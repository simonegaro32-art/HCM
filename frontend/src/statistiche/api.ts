// Statistiche della Direzione (W-REP-001…005; HCM-08 API-015). Tipi solo dal contratto OpenAPI: nomi, definizioni e numeri li dà
// il server; qui si scelgono periodo e sedi e si scrivono i valori. Un dato che manca si dice a parole, mai con uno zero.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova, type Esito, type Problema } from "../operatori/api";

type S = components["schemas"];
export type Registro = S["RepRegistro"];
export type Definizione = S["RepDefinizione"];
export type Domanda = S["RepDomanda"];
export type EsitoStatistiche = S["RepEsito"];
/** Con l'id e l'ora fino a cui se ne può scaricare il file. */
export type Calcolato = S["RepCalcolato"];
export type Lavoro = S["RepLavoro"];
export type Misura = S["RepMisura"];
export type Gruppo = Definizione["group"];

const dove = (tenantId: string) => ({ tenant_id: tenantId });
export const leggiRegistro = (client: Client, tenantId: string, segnale?: AbortSignal) =>
  prova<Registro>(() => client.GET("/api/v1/tenants/{tenant_id}/reporting/metrics", { params: { path: dove(tenantId) }, ...(segnale ? { signal: segnale } : {}) }));
const problema = (stato: number, code = ""): Esito<never> => ({ tipo: "problema", problema: { stato, code, campi: [] } });
/** Perché un calcolo in coda non è riuscito, come se la risposta fosse arrivata subito. */
const NON_RIUSCITO: Record<NonNullable<Lavoro["error"]>, Esito<never>> = { troppo_lento: problema(503, "statistiche_troppo_lente"), non_consentito: problema(404), non_valido: problema(422), non_riuscito: problema(500) };
/** Ogni quanto si chiede se un calcolo in coda è pronto, e quante risposte mancate di fila si sopportano. */
export const RITMO = { ms: 2000, mancate: 5 };
const aspetta = (segnale: AbortSignal) => new Promise<void>((fatto) => {
  if (segnale.aborted) return fatto();
  const t = setTimeout(fatto, RITMO.ms);
  segnale.addEventListener("abort", () => { clearTimeout(t); fatto(); }, { once: true });
});
const passeggera = (r: Esito<unknown>) => r.tipo === "rete" || (r.tipo === "problema" && r.problema.stato >= 500);

/** Una domanda lunga va in coda (202): si chiede a che punto è finché è pronta. `suCoda` dà il suo id, con cui la si può
 *  ritrovare (`ripresa`) se si è smesso di aspettare. Dopo `suCoda`, «rete» vuol dire che non si sa com'è andata: il calcolo va avanti. */
export async function calcola(client: Client, tenantId: string, corpo: Domanda, segnale: AbortSignal, suCoda: (id: string) => void, ripresa?: string): Promise<Esito<Calcolato>> {
  let id = ripresa;
  if (!id) {
    const r = await prova<Calcolato | Lavoro>(() => client.POST("/api/v1/tenants/{tenant_id}/reporting/queries", { params: { path: dove(tenantId) }, body: corpo, signal: segnale }));
    if (r.tipo !== "ok") return r;
    if (!("state" in r.dati)) return { tipo: "ok", dati: r.dati };
    id = r.dati.query_id;
  }
  const query_id = id;
  suCoda(query_id);
  for (let mancate = 0; ;) {
    await aspetta(segnale);
    if (segnale.aborted) return { tipo: "rete" };
    const x = await prova<Lavoro>(() => client.GET("/api/v1/tenants/{tenant_id}/reporting/queries/{query_id}", { params: { path: { ...dove(tenantId), query_id } }, signal: segnale }));
    if (x.tipo !== "ok") {
      if (ripresa && x.tipo === "problema" && x.problema.stato === 404) return calcola(client, tenantId, corpo, segnale, suCoda); // scaduta: si rifà
      if (!passeggera(x)) return x;
      if (++mancate >= RITMO.mancate) return { tipo: "rete" };
      continue;
    }
    mancate = 0;
    if (x.dati.state === "fallito") return NON_RIUSCITO[x.dati.error ?? "non_riuscito"];
    if (x.dati.state === "pronto" && x.dati.result) return { tipo: "ok", dati: { ...x.dati.result, query_id, available_until: x.dati.available_until } };
  }
}

// --- Periodi: giorni di calendario AAAA-MM-GG, senza ore né fusi ------------------------------------------------------------

export type Periodo = "mese_scorso" | "questo_mese" | "ultimi_7" | "date";
export const PERIODI: { valore: Periodo; testo: string }[] = [
  { valore: "mese_scorso", testo: "Mese scorso" }, { valore: "questo_mese", testo: "Questo mese" }, { valore: "ultimi_7", testo: "Ultimi 7 giorni, oggi escluso" }, { valore: "date", testo: "Scegli le date" },
];
const giorno = (d: Date) => d.toISOString().slice(0, 10);
const utc = (iso: string) => new Date(`${iso}T00:00:00Z`);
/** Una data che non si legge (il campo accetta anni di sei cifre) resta com'è: la ferma `controllaDate`. */
export const piuGiorni = (iso: string, n: number) => { const t = utc(iso).getTime() + n * 86_400_000; return Number.isNaN(t) ? iso : giorno(new Date(t)); };
const primoDelMese = (iso: string, mesi: number) => { const d = utc(iso); return giorno(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + mesi, 1))); };
/** Oggi nel calendario della sede, non in quello del computer. */
export const oggiIn = (fuso: string, adesso = new Date()) => new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(adesso);

/** Primo e ultimo giorno, tutti e due compresi. */
export function giorniDi(p: Exclude<Periodo, "date">, oggi: string): { da: string; a: string } {
  if (p === "mese_scorso") return { da: primoDelMese(oggi, -1), a: piuGiorni(primoDelMese(oggi, 0), -1) };
  if (p === "questo_mese") return { da: primoDelMese(oggi, 0), a: piuGiorni(primoDelMese(oggi, 1), -1) };
  return { da: piuGiorni(oggi, -7), a: piuGiorni(oggi, -1) };
}
export function controllaDate(da: string, a: string, massimo: number): string | undefined {
  if (!da || !a) return "Errore: scegli il primo e l'ultimo giorno.";
  if (![da, a].every((g) => /^2[01]\d\d-/.test(g))) return "Errore: controlla l'anno delle date.";
  if (a < da) return "Errore: l'ultimo giorno viene prima del primo.";
  if ((utc(a).getTime() - utc(da).getTime()) / 86_400_000 + 1 > massimo) return `Errore: il periodo può durare al massimo ${massimo} giorni.`;
  return undefined;
}
export const data = (iso: string) => iso.split("-").reverse().join("/");

// --- Testi ------------------------------------------------------------------------------------------------------------------

export const GRUPPI: { gruppo: Gruppo; titolo: string }[] = [
  { gruppo: "domanda", titolo: "Richieste e prestazioni" }, { gruppo: "esiti", titolo: "Come sono andate le visite" }, { gruppo: "puntualita", titolo: "Puntualità" }, { gruppo: "durata", titolo: "Durata" },
  { gruppo: "attesa", titolo: "Attesa" }, { gruppo: "urgenze", titolo: "Urgenze" }, { gruppo: "continuita", titolo: "Continuità" },
  { gruppo: "operatori", titolo: "Operatori" }, { gruppo: "mezzi", titolo: "Mezzi" }, { gruppo: "viaggi", titolo: "Viaggi" },
  { gruppo: "costi", titolo: "Costi dei giri del periodo" }, { gruppo: "margini", titolo: "Costi, ricavi e margini delle visite" },
];
/** Gruppi che non dipendono dalle visite scelte: con un filtro il server non dà numeri. */
export const SENZA_FILTRI: readonly Gruppo[] = ["operatori", "mezzi", "viaggi", "costi"];
/** «Impegni fuori disponibilità» vale per le persone e per i mezzi: ogni riga sta con i suoi. */
export const gruppoDi = (m: Misura, d: Definizione): Gruppo => (m.measure === "vehicles" ? "mezzi" : d.group);
const MISURA: Record<string, string> = {
  "KPI-VIS-14 rate": "Visite in ritardo, in percentuale", "KPI-VIS-15 mean": "Anticipo medio", "KPI-VIS-20 count": "Urgenze richieste", "KPI-VIS-20 satisfied": "Urgenze completate", "KPI-VIS-20 rate": "Urgenze completate, in percentuale",
  "KPI-RIS-13 people": "Ore impegnate fuori da quelle lavorabili", "KPI-RIS-13 vehicles": "Ore impegnate con il mezzo fermo", "KPI-RIS-07 planned": "Ore di visita previste", "KPI-RIS-07 actual": "Ore di visita svolte",
  "KPI-RIS-06 actual": "Ore impegnate effettive", "KPI-RIS-06 actual_rate": "Uso effettivo delle ore lavorabili", "KPI-RIS-11 count": "Mezzi usati", "KPI-RIS-11 planned": "Ore di uso dei mezzi", "KPI-RIS-11 difference": "Ore disponibili rimaste dei mezzi",
  "KPI-RIS-12 planned_rate": "Uso delle ore disponibili dei mezzi", "KPI-RIS-12 actual_rate": "Uso effettivo dei mezzi", "KPI-LOG-01 planned": "Chilometri previsti", "KPI-LOG-01 actual": "Chilometri effettivi", "KPI-LOG-02 planned": "Viaggio dei mezzi previsto",
  "KPI-LOG-02 buffer": "Margine di sicurezza sui viaggi", "KPI-LOG-02 actual": "Viaggio dei mezzi effettivo", "KPI-LOG-03 planned": "Viaggio delle persone previsto", "KPI-LOG-03 actual": "Viaggio delle persone effettivo", "KPI-LOG-04 planned": "Attese previste durante i giri",
  "KPI-LOG-04 actual": "Attese effettive", "KPI-LOG-05 planned": "Rientri in sede previsti", "KPI-LOG-05 actual": "Rientri in sede effettivi", "KPI-LOG-06 planned_rate": "Viaggio rispetto alle visite, previsto", "KPI-LOG-06 actual_rate": "Viaggio rispetto alle visite, effettivo",
  "KPI-ECO-03 buffer": "Margine di sicurezza sui viaggi, non compreso nel costo", "KPI-ECO-13 completed": "Per visite completate", "KPI-ECO-13 unproductive": "Per visite annullate, interrotte o non eseguite", "KPI-ECO-13 open": "Per visite senza un esito", "KPI-ECO-13 unattributed": "Di nessuna visita",
};
/** Nome della riga: quello del registro, salvo gli indicatori che danno più numeri. */
export const nomeRiga = (m: Misura, d: Definizione) => MISURA[`${m.metric_key} ${m.measure}`] ?? d.label;
/** Di che cosa sono fatti i rapporti: «60 su 80 prestazioni». */
const BASE: Record<string, [una: string, tante: string]> = {
  "KPI-VIS-10": ["prestazione", "prestazioni"], "KPI-VIS-11": ["prestazione", "prestazioni"], "KPI-VIS-18": ["prestazione completata", "prestazioni completate"], "KPI-VIS-20": ["urgenza", "urgenze"], "KPI-VIS-21": ["urgenza completata", "urgenze completate"],
  "KPI-VIS-09": ["visita chiusa", "visite chiuse"], "KPI-VIS-16": ["visita completata", "visite completate"], "KPI-VIS-17": ["visita completata", "visite completate"], "KPI-VIS-22": ["visita confrontabile", "visite confrontabili"],
};
const n = (x: number, cifre = 0) => x.toLocaleString("it-IT", { maximumFractionDigits: cifre, minimumFractionDigits: cifre, useGrouping: true });
const UNITA: Record<Misura["unit"], string> = { richieste: "", prestazioni: "", visite: "", percento: "%", minuti: " min", ore: " ore", ore_persona: " ore", ore_mezzo: " ore", km: " km", rientri: "", persone: "", mezzi: "", euro: " €", euro_visita: " €" };
const INTERI: readonly Misura["unit"][] = ["richieste", "prestazioni", "visite", "persone", "mezzi", "rientri"];
const SOLDI: readonly Misura["unit"][] = ["euro", "euro_visita"];
export const valore = (m: Misura) => (m.value === null ? "Non calcolabile" : INTERI.includes(m.unit) ? n(m.value) : `${n(m.value, SOLDI.includes(m.unit) ? 2 : 1)}${UNITA[m.unit]}`);

/** Accanto al numero: su quanti fatti è calcolato, o perché manca. */
export function suCheCosa(m: Misura): string {
  const q = m.quality;
  if (diCosti(m)) return suCheCosaCosti(m);
  if (m.metric_key.startsWith("KPI-RIS") || m.metric_key.startsWith("KPI-LOG")) return suCheCosaRisorse(m);
  const [una, tante] = BASE[m.metric_key] ?? ["visita cominciata", "visite cominciate"];
  const fatti = (x: number) => `${n(x)} ${x === 1 ? una : tante}`;
  if (q.reason === "filter_not_supported") return "Riguarda solo le urgenze: togli il filtro «Ordinaria»";
  if (q.reason === "zero_denominator") return `Nessuna ${una} nel periodo`;
  const mancano = (q.expected_count ?? 0) - (q.valid_count ?? 0);
  const resta = q.reason === "pending_outcome" ? `${n(mancano)} ${mancano === 1 ? "visita non ha" : "visite non hanno"} ancora un esito` : `${n(mancano)} non si possono confrontare`;
  if (q.status === "unavailable" && q.reason === "pending_outcome") return `Dati insufficienti: ${resta}`;
  if (q.status === "unavailable") return `Dati insufficienti: nessuna delle ${n(q.expected_count ?? 0)} visite si può confrontare`;
  if (m.denominator === null || m.numerator === null) return "";
  const base = m.unit === "percento" ? `${n(m.numerator)} su ${fatti(m.denominator)}` : `Media su ${fatti(m.denominator)}`;
  return q.status === "partial" ? `${base}. Dato parziale: ${resta}` : base;
}

const diCosti = (m: Misura) => m.metric_key.startsWith("KPI-ECO") || m.metric_key === "KPI-LOG-10";
const DEL_PERIODO = ["KPI-ECO-01", "KPI-ECO-02", "KPI-ECO-03", "KPI-ECO-04", "KPI-ECO-05", "KPI-ECO-06", "KPI-ECO-07", "KPI-ECO-13"];
/** Costi e ricavi: su quanti giri o visite è fatto il totale, e se ne mancano che cosa manca. */
function suCheCosaCosti(m: Misura): string {
  const q = m.quality;
  const validi = q.valid_count ?? 0, attesi = q.expected_count ?? 0;
  const giri = DEL_PERIODO.includes(m.metric_key);
  if (q.reason === "zero_denominator") return m.metric_key === "KPI-ECO-12" && q.expected_count !== 0 ? "Il ricavo è zero: la percentuale non si può calcolare" : "Nessuna visita completata nel periodo";
  const fatti = giri ? (attesi === 1 ? "1 giro" : `${n(attesi)} giri`) : attesi === 1 ? "1 visita completata" : `${n(attesi)} visite completate`;
  if (q.status === "complete") return attesi === 0 ? (giri ? "Nessun giro nel periodo" : "Nessuna visita completata nel periodo") : `Su ${fatti}`;
  const perche = q.reason === "missing_rate" ? "mancano delle tariffe" : "di alcuni giri non si conoscono tempi o chilometri";
  return q.status === "unavailable" ? `Dati insufficienti: ${perche}` : `Dato parziale: ${n(validi)} su ${fatti}, perché ${perche}`;
}

/** Operatori, mezzi e viaggi: ore e chilometri sono somme, quindi si dice solo quanto manca. */
function suCheCosaRisorse(m: Misura): string {
  const q = m.quality;
  const validi = q.valid_count ?? 0, attesi = q.expected_count ?? 0;
  if (q.reason === "zero_denominator") return m.metric_key === "KPI-LOG-06" ? "Nessuna visita nei giri del periodo" : "Nessuna ora lavorabile nel periodo: controlla i turni";
  const base = m.numerator !== null && m.denominator !== null ? `${n(m.numerator, 1)} ore su ${n(m.denominator, 1)}` : "";
  if (q.status === "complete") return base;
  const fatti = m.metric_key === "KPI-LOG-01" ? `${n(validi)} tratte su ${n(attesi)} hanno i chilometri` : m.metric_key === "KPI-RIS-07" ? `si conoscono ${n(validi)} visite su ${n(attesi)}` : `${n(validi)} giri su ${n(attesi)} hanno tempi di viaggio completi`;
  if (q.status === "unavailable") return `Dati insufficienti: ${fatti}`;
  return `${base ? `${base}. ` : ""}Dato parziale: ${fatti}`;
}

/** Numeri che il programma non può dare in nessun periodo: si nominano insieme sotto la tabella, non uno per riga. */
export const mancaSempre = (m: Misura) => m.quality.reason === "not_measured" || (m.quality.reason === "missing_data" && m.quality.expected_count == null);
export const PERCHE_MANCA: { motivo: NonNullable<Misura["quality"]["reason"]>; titolo: string; perche: string }[] = [
  { motivo: "missing_data", titolo: "Non calcolabili", perche: "Servono gli orari in cui ogni mezzo si può usare, e il programma non li ha ancora." },
  { motivo: "not_measured", titolo: "Non misurati", perche: "Il programma non segue persone e mezzi per strada: di viaggi, attese e rientri conosce solo la previsione." },
];

export type Qualifica = NonNullable<EsitoStatistiche["qualifications"]>[number];
export const ore = (x: number | null) => (x === null ? "Non calcolabile" : `${n(x, 1)} ore`);
export const percento = (x: number | null) => (x === null ? "Non calcolabile" : `${n(x, 1)}%`);
/** Ore svolte di una qualifica: quante visite si conoscono, quando non sono tutte. */
export const visiteNote = (q: Qualifica) => (q.actual_quality.status === "complete" ? "" : ` (si conoscono ${n(q.actual_quality.valid_count ?? 0)} visite su ${n(q.actual_quality.expected_count ?? 0)})`);
export type PerPrestazione = NonNullable<EsitoStatistiche["services"]>[number];
export const euro = (x: number | null) => (x === null ? "Non calcolabile" : `${n(x, 2)} €`);
/** Accanto a un totale per prestazione: su quante visite, quando non sono tutte. */
export const suVisite = (note: number, tutte: number) => (note === tutte ? "" : ` (su ${n(note)} ${note === 1 ? "visita" : "visite"} di ${n(tutte)})`);

export type TariffaMancante = NonNullable<EsitoStatistiche["missing_rates"]>[number];
/** Le tariffe da inserire, a parole. Il ricavo è facoltativo: si dice a parte. */
export function testoMancanti(tutte: TariffaMancante[]): { costi: string; ricavi: string } {
  const nomi = (kind: TariffaMancante["kind"]) => tutte.filter((t) => t.kind === kind).map((t) => t.name ?? "");
  const ore = nomi("orario_qualifica");
  const costi = [
    ore.length ? `il costo orario di ${ore.join(", ")}` : "", nomi("chilometro").length ? "il costo al chilometro" : "", nomi("orario_operatore").length ? "il costo orario di chi è salito su un mezzo senza una visita sua" : "",
  ].filter(Boolean).join("; ");
  return { costi, ricavi: nomi("ricavo_prestazione").join(", ") };
}
export const NASCOSTO = "Non mostrato";

export const ESITI: Record<NonNullable<EsitoStatistiche["reasons"]>[number]["outcome"], string> = { annullata: "Annullata", interrotta: "Interrotta", non_eseguita: "Non eseguita" };
export const STATO_PERIODO: Record<EsitoStatistiche["period_state"], string | undefined> = {
  concluso: undefined,
  in_corso: "Attenzione: il periodo non è ancora finito, quindi i numeri cambieranno.",
  futuro: "Attenzione: il periodo non è ancora cominciato. Si vedono solo le visite e le prestazioni già previste.",
};

export function testoErroreStatistiche(p: Problema): string {
  if (p.code === "statistiche_troppo_lente") return "Errore: il calcolo richiede troppo tempo. Scegli un periodo più breve o meno sedi.";
  if (p.code === "statistiche_occupate") return "Errore: un'altra statistica è in corso. Riprova tra poco.";
  if (p.stato === 403) return "Errore: le statistiche le vede solo la Direzione.";
  if (p.stato === 404) return "Errore: una delle sedi o la prestazione scelta non è più disponibile. Ricarica la pagina.";
  if (p.campi.some((c) => c.codice === "confronto_troppo_lungo")) return "Errore: sono troppe parti da confrontare. Scegli meno sedi, un periodo più breve, oppure un punto ogni settimana o ogni mese.";
  if (p.stato === 422) return "Errore: periodo o filtri non validi. Controllali e riprova.";
  return "Errore: il calcolo non è riuscito. Riprova tra poco.";
}

// --- Confronti (DEC-202, DEC-203) -------------------------------------------------------------------------------------------

type Differenza = NonNullable<NonNullable<EsitoStatistiche["parts"]>[number]["differences"]>[number];
const PERCHE_NO: Record<NonNullable<Differenza["reason"]>, string> = {
  missing_value: "Non calcolabile", partial_total: "Non si confronta: uno dei due totali è parziale", period_not_finished: "Non si confronta: uno dei due periodi non è finito",
};
/** Quanto è cambiato, con il segno. Di una percentuale si dicono i punti, non la percentuale della percentuale. */
export function testoDifferenza(d: Differenza, m: Misura): string {
  if (d.absolute === null) return PERCHE_NO[d.reason ?? "missing_value"];
  const cifre = INTERI.includes(m.unit) ? 0 : SOLDI.includes(m.unit) ? 2 : 1;
  const conSegno = (x: number, c: number) => { const t = n(x, c); return Number(x.toFixed(c)) === 0 ? n(0, c) : x > 0 ? `+${t}` : t; };
  if (Number(d.absolute.toFixed(cifre)) === 0) return "Uguale";
  const quanto = `${conSegno(d.absolute, cifre)}${m.unit === "percento" ? " punti" : UNITA[m.unit]}`;
  return d.relative === null ? quanto : `${quanto} (${conSegno(d.relative, 1)}%)`;
}
/** Il numero accanto a una riga del grafico: corto, con l'unità. */
export const valoreAsse = (v: number, m: Misura) => `${v.toLocaleString("it-IT", { maximumFractionDigits: 2 })}${UNITA[m.unit]}`;
