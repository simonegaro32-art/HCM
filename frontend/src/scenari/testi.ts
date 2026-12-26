// Testi degli scenari, dei ritardi e dei controlli: italiano semplice, senza codici tecnici.
import { testoCausa } from "../conflitti/testi";
import type { Problema } from "../operatori/api";
import type { Controllo, NuovoRitardo, Ricerca, StatoRitardo } from "./api";

export const AVVISO_SCENARI = "Sono proposte: finché non ne confermi una, nessuna visita cambia. La conferma vale per tutto lo scenario insieme.";

const EXTRA: Record<string, string> = {
  non_valutata: "motivo non accertato",
  tempo_scaduto: "il tempo di calcolo è finito prima di trovare una soluzione",
  gia_iniziata: "la visita è già cominciata",
  ritardo_approvato: "ha un ritardo già accettato dal paziente: si cambia solo con «Modifica la visita»",
  ritardo_oltre_soglia: "ritarderebbe più del massimo consentito",
  turni_mancanti: "turni di quel giorno non ancora caricati",
};
export const testoMotivoVisita = (c: string) => EXTRA[c] ?? testoCausa(c);

/** Perche non c'e nessuno scenario, e che cosa fare. */
export function spiegaNessuno(r: Pick<Ricerca, "result_class">): string {
  if (r.result_class === "DATA_UNAVAILABLE") return "Non è stato possibile calcolare i viaggi. Controlla le coordinate della sede e i domicili dei pazienti; se ci sono già, cerca di nuovo tra qualche minuto.";
  if (r.result_class === "TIME_LIMIT_NO_SOLUTION") return "Il tempo di calcolo è finito senza trovare una soluzione. Non vuol dire che non ci sia: cerca di nuovo.";
  if (r.result_class === "ERROR") return "Il calcolo non è riuscito per un problema del sistema. Cerca di nuovo.";
  return "Con i turni e i veicoli di adesso nessuna di queste visite si può sistemare. Cambia turni o veicoli e cerca di nuovo, oppure senti i pazienti e sposta o annulla le visite.";
}

const PER_CODICE: Record<string, string> = {
  nessuna_visita_da_sistemare: "adesso nessuna di queste visite ha bisogno di essere riorganizzata, oppure il loro giro è già finito.",
  visita_non_disponibile: "una visita non è più disponibile in questa sede. Aggiorna la pagina.",
  scenario_non_disponibile: "lo scenario non è più disponibile. Cerca di nuovo.",
  ricerca_non_disponibile: "questa ricerca non è più disponibile. Cerca di nuovo.",
  proposta_superata: "lo scenario non è più valido: sono passati 15 minuti, oppure una delle visite è cambiata o è cominciata. Cerca di nuovo.",
  digest_diverso: "lo scenario è cambiato dopo che l'hai letto. Cerca di nuovo.",
  proposta_gia_confermata: "questo scenario risulta già confermato. Chiudi per vedere le visite aggiornate.",
  proposta_non_valida: "il server ha ricontrollato lo scenario e non è più possibile. Cerca di nuovo.",
  visita_non_modificabile: "una delle visite è già cominciata, finita o annullata. Cerca di nuovo.",
  occorrenza_gia_confermata: "la visita urgente è già stata confermata. Chiudi e aggiorna la pagina.",
  conflitto_concorrente: "un'altra operazione sta usando le stesse risorse. Riprova tra poco.",
  verifica_paziente_mancante: "manca la verifica con almeno un paziente.",
  verifica_paziente_negativa: "un paziente non ha accettato: questo scenario non si può confermare. Scegline un altro.",
  verifica_paziente_fuori_finestra: "l'ora di una verifica non va bene: deve essere nelle ultime 72 ore, non nel futuro e dopo l'accordo precedente.",
  selezione_non_valida: "le verifiche non corrispondono allo scenario. Cerca di nuovo.",
  cambio_mezzo_da_approvare: "un operatore cambia veicolo durante il turno e questo cambio non è stato approvato.",
};
/** Il server ha gia applicato questo scenario: non si puo dire che nulla e cambiato. */
export const GIA_FATTO: ReadonlySet<string> = new Set(["proposta_gia_confermata", "occorrenza_gia_confermata"]);

export function testoErroreScenari(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  const t = p.campi.map((c) => PER_CODICE[c.codice]).find(Boolean) ?? PER_CODICE[p.code];
  if (t) return p.code === "nessuna_visita_da_sistemare" || GIA_FATTO.has(p.code) ? `Attenzione: ${t}` : `Errore: ${t} Nessuna visita è cambiata.`;
  if (p.stato === 404) return "Errore: non è più disponibile in questa sede. Aggiorna la pagina.";
  if ([409, 412, 428].includes(p.stato)) return "Errore: lo stato è cambiato nel frattempo. Nessuna visita è cambiata: cerca di nuovo.";
  if (p.stato === 422) return "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stata eseguita: riprova tra poco.`;
  return `Errore: ${azione} non è riuscita. Riprova.`;
}
export const TESTO_INCERTO = "Attenzione: il server non ha risposto. Non sappiamo se la conferma è arrivata. Premi di nuovo «Conferma lo scenario»: non crea doppioni. Oppure chiudi: la pagina rilegge i dati dal server.";

const MOTIVO: Record<NuovoRitardo["reason"], string> = {
  traffico: "Traffico o viaggio più lungo", prestazione_prolungata: "Prestazione più lunga del previsto", paziente_non_pronto: "Paziente non pronto o assente", imprevisto: "Imprevisto", altro: "Altro",
};
export const MOTIVI_RITARDO = (Object.keys(MOTIVO) as NuovoRitardo["reason"][]).map((valore) => ({ valore, testo: MOTIVO[valore] }));

export const ESITO_RITARDO: Record<StatoRitardo, string> = {
  assorbito: "Ritardo assorbito: rientra nelle attese e nei margini",
  orario_mancato: "Orario mancato (!): comincerà dopo l'ora concordata col paziente",
  rischio_turno: "Turno a rischio (!): la squadra rientrerebbe oltre il turno o su un altro impegno",
};
export const TIPO_CONTROLLO: Record<Controllo["kind"], string> = { giorno_prima: "Il giorno prima", pre_avvio: "Prima dell'inizio", manuale: "Chiesto da una persona" };
