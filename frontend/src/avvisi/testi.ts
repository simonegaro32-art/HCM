// Testi del centro avvisi: italiano semplice, mai il nome del paziente (UI-PR-05).
import { testoCausa } from "../conflitti/testi";
import type { Meta } from "../hub/contesto";
import type { Problema } from "../operatori/api";
import { quandoSede } from "../trasferimenti/ora";
import type { Avviso } from "./api";

type Categoria = Avviso["category"];

export const GRAVITA: Record<Avviso["severity"], string> = { urgente: "Urgente (!)", importante: "Importante", informativa: "Informativo" };
/** Solo quelle che arrivano all'ufficio: le altre sono per l'app degli operatori. */
export const CATEGORIE: { valore: Categoria; testo: string }[] = [
  { valore: "conflitto", testo: "Visite con problemi" }, { valore: "esecuzione", testo: "Visite non fatte" }, { valore: "segnalazione", testo: "Segnalazioni dagli operatori" },
  { valore: "registrazione", testo: "Registrazioni da controllare" }, { valore: "passaggio", testo: "Operatori da avvisare" }, { valore: "trasferimento", testo: "Richieste trasferite" },
  { valore: "mezzo", testo: "Mezzi e rientri" }, { valore: "domicilio", testo: "Indirizzi da controllare" },
  { valore: "messaggio", testo: "Messaggi urgenti" },
];
const TITOLI: Partial<Record<Avviso["code"], string>> = {
  registrazione_da_controllare: "Registrazioni dal telefono da controllare", visita_non_eseguita: "Visita non eseguita", visita_interrotta: "Visita interrotta",
  imprevisto_segnalato: "Imprevisto segnalato da un operatore", turno_finito_prima: "Turno finito prima", passaggio_da_comunicare: "Operatore di prima da avvisare",
  richiesta_trasferita: "Richiesta arrivata da un'altra sede", mezzo_senza_segnale: "Mezzo senza segnale", rientro_in_ritardo: "Rientro in ritardo",
  domicilio_da_controllare: "Indirizzo da controllare", messaggio_urgente: "Messaggio urgente da un operatore", urgenza_passata: "Messaggio urgente passato a un'altra persona",
  urgenza_senza_responsabile: "Messaggio urgente rimasto senza responsabile",
};
export const titolo = (a: Pick<Avviso, "code" | "cause_code">) => (a.code === "conflitto_aperto" ? testoCausa(a.cause_code ?? "") : (TITOLI[a.code] ?? "Altro avviso"));

const MOTIVI: Record<string, string> = {
  traffico: "Traffico o strada chiusa", mezzo: "Problema col veicolo", attrezzatura: "Problema con l'attrezzatura", accesso: "Impossibile arrivare o entrare", sicurezza: "Problema di sicurezza",
  motivo_personale: "Motivo personale", altro: "Altro motivo",
};

/** Di chi, di che cosa e di quando si parla, in una riga. */
export function dettaglio(a: Avviso): string {
  const t: string[] = [];
  if (a.report) t.push(MOTIVI[a.report.reason_code] ?? "Altro motivo");
  if (a.operator_name) t.push(a.operator_name);
  if (a.vehicle_code) t.push(`Veicolo ${a.vehicle_code}`);
  const prima = a.visits.find((v) => v.starts_at !== null);
  if (prima?.starts_at) t.push(a.count > 1 ? `${a.count} visite, la prima del ${quandoSede(prima.starts_at, a.timezone)}` : `Visita del ${quandoSede(prima.starts_at, a.timezone)}`);
  else if (a.count > 1) t.push(`${a.count} richieste`);
  const r = a.vehicle_return;
  if (r) {
    t.push(`Rientro previsto il ${quandoSede(r.planned_return, a.timezone)}, ${r.overdue ? "non risulta rientrato" : `atteso il ${quandoSede(r.expected_return, a.timezone)}`}`);
    if (r.next_departure) t.push(`Deve ripartire il ${quandoSede(r.next_departure, a.timezone)}`);
  }
  return t.join(" · ");
}

/** Una fine turno arrivata tardi, senza turno o da un accesso revocato non segna nessuna visita: l'ufficio deve saperlo. */
export const daControllareAMano = (a: Avviso) =>
  a.code === "turno_finito_prima" && a.report && !a.report.operator_absent ? "Attenzione: l'operatore non risulta assente e le sue visite non sono state segnate. Controllale tu." : undefined;

/** Dove si va per occuparsene. */
export function mete(a: Avviso): { testo: string; meta: Meta }[] {
  const m: { testo: string; meta: Meta }[] = [];
  const v = a.visits.length === 1 ? a.visits[0] : undefined;
  if (v?.visit_id) m.push({ testo: "Apri la visita", meta: { t: "visita", id: v.visit_id } });
  else if (v?.request_id) m.push({ testo: "Apri la richiesta", meta: { t: "richiesta", id: v.request_id } });
  if (a.state === "aperto" && (a.category === "conflitto" || a.category === "registrazione")) m.push({ testo: "Vedi le visite con problemi", meta: { t: "conflitti" } });
  if (a.code === "turno_finito_prima" && a.operator_id) m.push({ testo: "Apri l'operatore", meta: { t: "operatore", id: a.operator_id } });
  if (a.state === "aperto" && a.category === "mezzo") m.push({ testo: "Vedi la mappa dei mezzi", meta: { t: "mappa" } });
  if (a.state === "aperto" && a.code === "domicilio_da_controllare") m.push({ testo: "Controlla l'indirizzo", meta: { t: "indirizzi" } });
  if (a.state === "aperto" && a.category === "messaggio") m.push({ testo: "Vedi i messaggi urgenti", meta: { t: "messaggi" } });
  return m;
}

export function testoErroreAvvisi(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione.";
  if (p.code === "avviso_gia_risolto") return "Errore: se n'è già occupata un'altra persona. L'elenco è aggiornato.";
  if (p.code === "avviso_si_chiude_da_solo") return "Errore: questo avviso si chiude da solo quando il problema è sistemato.";
  if (p.code === "contesto_sede_diverso") return "Errore: la sede di lavoro è cambiata in un'altra finestra. Passa di nuovo alla sede dell'avviso.";
  if (p.stato === 404) return "Errore: l'avviso non è più disponibile.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è riuscito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}
