// Testi della modifica assistita: italiano semplice, senza codici tecnici. Gli errori dicono cosa e successo e cosa fare.
import { testoCausa } from "../conflitti/testi";
import type { Problema } from "../operatori/api";
import type { CampoModifica, MotivoModifica } from "./modApi";

/** Elenco chiuso del contratto: un motivo nuovo senza testo non compila. */
const MOTIVO: Record<MotivoModifica, string> = {
  richiesta_paziente: "Lo chiede il paziente",
  indisponibilita_risorsa: "Operatore o veicolo non disponibile",
  esigenza_operativa: "Esigenza organizzativa",
  correzione_dati: "Correzione di un dato sbagliato",
  altro: "Altro",
};
export const MOTIVI = (Object.keys(MOTIVO) as MotivoModifica[]).map((valore) => ({ valore, testo: MOTIVO[valore] }));

export const CAMPO: Record<CampoModifica, string> = {
  start: "orario", duration: "durata", vehicle: "veicolo", operators: "operatori", address: "domicilio", travel: "orari del viaggio",
};

const VIOLAZIONI: Record<string, string> = {
  fuori_finestra: "L'orario è fuori dalla disponibilità della richiesta, già passato o non a quarti d'ora",
  numero_non_coerente: "Il numero di operatori non è quello previsto",
  dati_non_disponibili: "Tempi di viaggio non disponibili: controlla le coordinate della sede e il domicilio del paziente; se ci sono già, riprova tra qualche minuto",
  sovrapposizione: "Un operatore ha già un altro impegno in quell'orario",
  oltre_turno: "Un operatore ha segnalato lavoro oltre il turno in quell'orario",
  trasferimento_dopo_conferma: "Un operatore è trasferito in un'altra sede in quell'orario",
  account_sospeso: "L'account di un operatore è sospeso",
};
export const testoBlocco = (codice: string) => VIOLAZIONI[codice] ?? testoCausa(codice);

export const AVVISO_ANTEPRIMA = "Questa è solo un'anteprima: nulla è cambiato. La modifica vale solo dopo la conferma del server.";

const PER_CODICE: Record<string, string> = {
  visita_non_modificabile: "la visita è annullata, già partita o conclusa: non si può più modificare da qui.",
  cambio_mezzo_da_approvare: "un operatore cambia veicolo durante il turno e questo cambio non è stato approvato. Calcola di nuovo l'anteprima e approva i cambi elencati.",
  proposta_superata: "l'anteprima non è più valida: sono passati 15 minuti, oppure la visita o il domicilio sono cambiati nel frattempo. Calcola di nuovo l'anteprima.",
  proposta_gia_confermata: "questa modifica risulta già confermata. Chiudi per vederla aggiornata.",
  proposta_non_valida: "il server ha ricontrollato la modifica e non è più possibile. Calcola di nuovo l'anteprima.",
  conflitto_concorrente: "un'altra operazione sta usando le stesse risorse. Riprova tra poco.",
  occorrenza_gia_confermata: "l'occorrenza è già stata confermata. Chiudi per vedere la visita.",
  occorrenza_non_pianificabile: "l'occorrenza non è più da pianificare. Chiudi e aggiorna la pagina.",
  verifica_paziente_mancante: "manca la verifica col paziente: orario, durata o domicilio cambiano e il paziente deve accettare.",
  verifica_paziente_negativa: "il paziente non ha accettato: la modifica non si può confermare.",
  verifica_paziente_fuori_finestra: "l'ora della verifica non va bene: deve essere nelle ultime 72 ore, non nel futuro e dopo la verifica dell'accordo precedente.",
  motivo_mancante: "scegli il motivo della modifica.",
};

/** La visita esiste gia cosi: non si puo dire che nulla e cambiato. */
export const GIA_CONFERMATA: ReadonlySet<string> = new Set(["proposta_gia_confermata", "occorrenza_gia_confermata"]);
export const TESTO_INCERTO = "Attenzione: il server non ha risposto. Non sappiamo se la conferma è arrivata. Premi di nuovo «Conferma»: non crea doppioni. Oppure chiudi: la pagina rilegge i dati dal server.";

/** Nessun valore ricevuto viene riportato; la visita resta com'era in tutti questi casi. */
export function testoErroreModifica(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  const t = p.campi.map((c) => PER_CODICE[c.codice]).find(Boolean) ?? PER_CODICE[p.code];
  if (t) return GIA_CONFERMATA.has(p.code) ? `Attenzione: ${t}` : `Errore: ${t} Nulla è cambiato.`;
  if (p.stato === 404) return "Errore: la visita o l'anteprima non è più disponibile in questa sede. Chiudi e aggiorna la pagina.";
  if (p.stato === 412 || p.stato === 428 || p.stato === 409) return "Errore: lo stato è cambiato nel frattempo. Nulla è cambiato: calcola di nuovo l'anteprima.";
  if (p.stato === 422) return "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stata eseguita: riprova tra poco.`;
  return `Errore: ${azione} non è riuscita. Riprova.`;
}
