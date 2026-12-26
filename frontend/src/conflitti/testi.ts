// Testi dei conflitti operativi: italiano semplice, senza codici tecnici. Gli errori dicono cosa e successo e cosa fare.
import type { Problema } from "../operatori/api";
import type { Causa, Conflitto, Fattibilita, Registrazione, Rimedio, StatoConflitto } from "./api";

/** Tutte le cause del contratto: una causa nuova senza testo non compila. */
export const CAUSE: Record<Causa, string> = {
  fuori_turno: "Operatore fuori turno",
  in_pausa: "Operatore in pausa",
  rientro_oltre_turno: "Rientro dopo la fine del turno",
  qualifica_mancante: "Qualifica mancante",
  veicolo_indisponibile: "Veicolo non disponibile",
  sovrapposizione: "Impegni sovrapposti",
  ricomposizione_fuori_sede: "Equipaggio che cambia fuori sede",
  professionista_assente: "Professionista assente",
  non_sincronizzati: "Operatori non insieme",
  rientro_non_in_sede: "Rientro non in sede",
  cambio_non_approvato: "Cambio non approvato",
  non_consentito_fuori_sede: "Operazione non consentita fuori sede",
  da_approvare: "Da approvare",
  guida_mancante: "Nessuno abilitato alla guida",
  dati_non_disponibili: "Tempi di viaggio non disponibili",
  fuori_finestra: "Fuori dall'orario concordato col paziente",
  blocco_incoerente: "Orari del viaggio non coerenti",
  fermo_dopo_conferma: "Veicolo fermato dopo la conferma",
  trasferimento_dopo_conferma: "Operatore trasferito dopo la conferma",
  turno_cambiato: "Turno cambiato dopo la conferma",
  account_sospeso: "Account dell'operatore sospeso",
  oltre_turno: "Lavoro oltre il turno",
  scadenza_a_rischio: "Scadenza vicina",
  scadenza_superata: "Scadenza superata",
  assenza_dopo_conferma: "Operatore assente dopo la conferma",
  orario_mancato: "Orario mancato per un ritardo",
  rischio_turno: "Ritardo che supera il turno o un altro impegno",
};
export const testoCausa = (c: string) => (c === "non_valutata" ? "Non ancora controllata" : (CAUSE[c as Causa] ?? "Motivo non previsto"));
export const OPZIONI_CAUSA = (Object.keys(CAUSE) as Causa[]).map((valore) => ({ valore, testo: CAUSE[valore] })).sort((a, b) => a.testo.localeCompare(b.testo, "it"));

export const STATI: { valore: StatoConflitto; testo: string }[] = [
  { valore: "aperto", testo: "Aperti" },
  { valore: "risolto", testo: "Risolti" },
  { valore: "verificato", testo: "Verificati da una persona" },
];
export const FATTIBILITA: Record<Fattibilita, string> = {
  fattibile: "Fattibile",
  non_fattibile: "Non fattibile (!)",
  da_verificare: "Da verificare (?)",
};
export const RISOLUZIONE: Record<NonNullable<Conflitto["resolution_code"]>, string> = {
  rivalutazione: "Chiuso dal sistema: il problema non c'è più",
  conferma: "Chiuso con la conferma della visita",
  annullamento: "Chiuso con l'annullamento della visita",
  verifica_amministrativa: "Chiuso da una persona dopo il controllo",
};
export const TIPO_RIMEDIO: Record<Rimedio["kind"], string> = { veicolo: "Altro veicolo", operatore: "Altri operatori", slot: "Altro orario" };

export const eScadenza = (c: Causa) => c === "scadenza_a_rischio" || c === "scadenza_superata";
/** Altri motivi oltre alla causa principale. */
export const altriMotivi = (c: Pick<Conflitto, "cause_code" | "reason_codes">) => c.reason_codes.filter((m) => m !== c.cause_code).map(testoCausa);

export const AVVISO_CONFERMA = "La visita resta confermata finché una persona non la cambia: un conflitto non sposta e non annulla nulla.";
export const AVVISO_RIMEDI = "Sono solo anteprime controllate adesso: nulla è stato salvato e la visita non è cambiata. Per applicarne uno premi «Usa questo rimedio»: vedi prima gli effetti, poi confermi.";

export function testoErroreConflitti(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  if (p.code === "conflitto_non_risolto") return "Errore: il problema c'è ancora, quindi il conflitto resta aperto. Risolvilo, oppure cerca un rimedio, e riprova.";
  if (p.code === "conflitto_chiuso") return "Errore: il conflitto è già stato chiuso. Aggiorna l'elenco.";
  if (p.stato === 412 || p.stato === 428) return "Errore: il conflitto è cambiato dopo che l'hai letto. Aggiorna l'elenco e controlla di nuovo.";
  if (p.stato === 404) return "Errore: il conflitto non è più disponibile in questa sede. Aggiorna l'elenco.";
  if (p.stato === 409) return "Errore: lo stato è cambiato nel frattempo. Aggiorna l'elenco e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

/** Perché una registrazione fatta senza rete non è entrata nella visita. */
export const MOTIVI_TELEFONO: Record<Registrazione["code"], string> = {
  visita_cambiata: "intanto la visita era stata cambiata.",
  azione_non_ammessa: "la visita era già in un altro stato.",
  giro_non_partito: "l'ora registrata è prima della partenza del giro.",
  registrazione_scaduta: "è passato troppo tempo dalla fine del giro.",
  altra_visita_aperta: "la squadra risultava ancora in un'altra visita.",
  non_assegnata: "la visita non era più di quell'operatore.",
  ora_non_valida: "l'ora registrata non torna.",
  titolo_non_valido: "in quel momento il telefono non poteva lavorare senza rete.",
  assegnazione_non_eseguibile: "la visita aspettava ancora che l'operatore di prima fosse avvisato.",
  telefono_revocato: "l'accesso di quel telefono era stato chiuso prima dell'invio.",
};
export function testoErroreTelefono(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente di controllare le registrazioni di questa sede.";
  if (p.code === "registrazione_gia_controllata") return "Errore: la registrazione è già stata controllata da un'altra persona.";
  if (p.stato === 404) return "Errore: la registrazione non è più disponibile in questa sede.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. Riprova tra poco.`;
  return `Errore: operazione non riuscita (${azione.charAt(0).toLowerCase()}${azione.slice(1)}). Riprova.`;
}
