// Testi della pianificazione: italiano semplice, senza codici tecnici. Gli errori dicono cosa e successo e cosa fare.
import type { Problema } from "../operatori/api";
import type { Canale, ClasseRisultato, EsitoVerifica, LivelloCercato } from "./pianApi";

export const CANALI: { valore: Canale; testo: string }[] = [
  { valore: "telefono", testo: "Telefono" },
  { valore: "di_persona", testo: "Di persona" },
  { valore: "altro", testo: "Altro" },
];
export const ESITI: { valore: EsitoVerifica; testo: string }[] = [
  { valore: "accettato", testo: "Il paziente accetta" },
  { valore: "rifiutato", testo: "Il paziente rifiuta" },
  { valore: "non_raggiunto", testo: "Paziente non raggiunto" },
];

/** Motivi per cui un orario e stato scartato (i codici di scarto del server) in parole semplici. */
const SCARTO: Record<string, string> = {
  fuori_turno: "nessun operatore in turno in quell'orario",
  in_pausa: "gli operatori sono in pausa",
  rientro_oltre_turno: "il rientro finirebbe dopo la fine del turno",
  qualifica_mancante: "manca un operatore con la qualifica richiesta",
  veicolo_indisponibile: "nessun veicolo libero",
  sovrapposizione: "gli operatori hanno già un altro impegno",
  cambio_mezzo: "un operatore dovrebbe cambiare veicolo nel turno",
  cambio_non_approvato: "un operatore dovrebbe cambiare veicolo nel turno e serve la tua approvazione",
  guida_mancante: "nessun operatore abilitato alla guida",
  dati_non_disponibili: "tempi di viaggio non disponibili",
  ritardo_oltre_soglia: "una visita già confermata ritarderebbe più del massimo consentito",
  blocco_incoerente: "la squadra è già partita e da allora sono cambiati i tempi di strada o di preparazione",
  turni_mancanti: "turni di quel giorno non ancora caricati",
  fuori_finestra: "il veicolo sarebbe già dovuto partire o l'orario è fuori dalla finestra richiesta",
};
export const testoScarto = (codice: string) => SCARTO[codice] ?? "motivo non previsto";
/** Elenco dei motivi con quante volte ricorrono, dal piu frequente. */
export function motiviScarto(codici: Record<string, number>): string[] {
  return Object.entries(codici).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([c, n]) => c === "turni_mancanti" ? testoScarto(c) : `${testoScarto(c)} (${n} ${n === 1 ? "orario" : "orari"})`);
}

export const NOTA_DATA_UNAVAILABLE = "Non è stato possibile calcolare il viaggio, quindi nessun orario è stato proposto. Controlla che ci siano le coordinate della sede (si inseriscono in «Sedi») e l'indirizzo del paziente. Se ci sono già, il servizio dei tempi di viaggio non risponde: cerca di nuovo tra qualche minuto. Le visite già confermate restano come sono e il sistema riprova da solo al prossimo riesame.";
export const NOTA_SENZA_TURNI = "Per quel giorno la sede non ha ancora nessun turno, quindi nessun orario è stato proposto. Non vuol dire che la visita non si possa fare: carica i turni in «Turni» e cerca di nuovo. Intanto la visita resta in attesa. Il riesame la ricontrolla anche da solo, se cade nei prossimi 62 giorni.";
export const NOTA_SERIE_SENZA_TURNI = "Nessuna visita della serie si può proporre adesso: per alcune date la sede non ha ancora i turni. Qui sotto trovi le date e i motivi.";
/** Mancano solo i turni del giorno (non i tempi di viaggio): cambia la spiegazione e cosa deve fare l'Amministrativo. */
export const mancanoTurni = (codici: Iterable<string>): boolean => { const c = new Set(codici); return c.has("turni_mancanti") && !c.has("dati_non_disponibili"); };
export const NOTA_TEMPO_PARZIALE = "La ricerca si è fermata dopo 5 secondi: questi sono i migliori orari trovati finora e ce ne possono essere altri. Puoi cercare di nuovo.";
export const NOTA_TEMPO_NESSUNO = "La ricerca si è fermata dopo 5 secondi senza trovare un orario. Non vuol dire che non ce ne siano: cerca di nuovo.";
export const NOTA_ESAURITA = "Abbiamo controllato tutti gli orari possibili nella finestra (ogni 15 minuti): nessuno è libero in quel giorno.";

export const NOTA_ESAURITA_INSIEME = "Da sola avrebbe degli orari liberi, ma non insieme alle altre visite proposte: operatori o veicoli non bastano per tutte. Conferma prima le altre, poi cerca di nuovo per questa.";
export const NOTA_CAMBIO_MEZZO = "Un orario ci sarebbe, ma solo se un operatore cambiasse veicolo nello stesso turno: questo lo decidi tu. Usa «Cerca slot» per questa visita e poi «Cambia a mano».";
export const NOTA_SERIE_NESSUNA = "Nessuna visita della serie si può proporre in automatico. Qui sotto trovi il motivo per ogni occorrenza.";
export const NOTA_IMPOSSIBILE = "Nessun orario possibile nella finestra, nemmeno da sola: con i turni, i veicoli e le qualifiche di adesso questa visita non si può fare in quel giorno.";
export const NOTA_ERRORE = "Il calcolo non è riuscito per un problema del sistema. Non vuol dire che non ci siano orari: cerca di nuovo. Se succede ancora, avvisa chi gestisce il sistema.";

export const NOTA_URGENTE_ESAURITA = "Nessun orario possibile nella finestra, nemmeno ritardando le visite già confermate fino al massimo consentito o spostandole. La richiesta resta in attesa e il sistema la riesamina da solo.";

const LIVELLO: Record<LivelloCercato["level"], string> = {
  territorio: "Squadre che hanno già un giro quel giorno",
  sede: "Partenza apposta dalla sede",
  riorganizzazione: "Riorganizzare le visite già confermate",
};
/** Dove si e cercato per un'urgenza e com'e finita, in una frase. */
export function testoLivello(l: LivelloCercato): string {
  const motivi = motiviScarto(l.codes);
  const perche = motivi.length ? `. Orari scartati: ${motivi.join("; ")}` : "";
  const tempo = l.complete ? "" : ", ma il tempo è finito prima di guardarli tutti";
  if (l.outcome === "non_disponibile") return `${LIVELLO[l.level]}: il sistema non lo fa ancora. Se serve, sposta tu una visita e cerca di nuovo.`;
  if (l.outcome === "trovati") return l.level === "riorganizzazione" ? `${LIVELLO[l.level]}: si può fare posto${tempo}. Le proposte sono qui sotto.` : `${LIVELLO[l.level]}: trovati degli orari${tempo}.`;
  if (l.outcome === "dati_mancanti" && mancanoTurni(Object.keys(l.codes))) return `${LIVELLO[l.level]}: per quel giorno la sede non ha ancora nessun turno.`;
  if (l.outcome === "dati_mancanti") return `${LIVELLO[l.level]}: non è stato possibile calcolare il viaggio.`;
  if (l.outcome === "parziale") return `${LIVELLO[l.level]}: nessun orario trovato${tempo}. Cerca di nuovo.`;
  return `${LIVELLO[l.level]}: nessun orario possibile${perche}.`;
}
export const NOTA_URGENTE_RIORGANIZZA = "Nessun orario è libero senza toccare le altre visite. Qui sotto trovi come fare posto spostando visite già confermate: decidi tu, e i pazienti a cui cambia l'orario vanno sentiti.";
export const DA_DOVE: Record<"territorio" | "sede", string> = { territorio: "Una squadra che ha già un giro quel giorno", sede: "Una squadra che parte apposta dalla sede" };
export const GIRO_PARTITO = "Questa squadra è già in giro: dopo la conferma avvisala tu, il sistema non la chiama.";

/** Spiegazione dell'esito di una ricerca; vuota se ci sono slot e l'esito e pieno. `insieme`: occorrenza rimasta fuori
 * da una proposta per la serie, dove a togliere gli orari sono le altre visite. */
export function spiegaEsito(classe: ClasseRisultato, conSlot: boolean, insieme = false, codici?: Record<string, number>): string | undefined {
  if (classe === "DATA_UNAVAILABLE" && mancanoTurni(Object.keys(codici ?? {}))) return NOTA_SENZA_TURNI;
  if (classe === "DATA_UNAVAILABLE") return NOTA_DATA_UNAVAILABLE;
  if (classe === "TIME_LIMIT_FEASIBLE") return NOTA_TEMPO_PARZIALE;
  if (classe === "TIME_LIMIT_NO_SOLUTION") return NOTA_TEMPO_NESSUNO;
  if (classe === "ERROR") return NOTA_ERRORE;
  if (classe === "INFEASIBLE_PROVEN") return NOTA_IMPOSSIBILE;
  if (classe === "SEARCH_EXHAUSTED_SUBDOMAIN" && !conSlot) return insieme ? (codici?.cambio_mezzo ? NOTA_CAMBIO_MEZZO : NOTA_ESAURITA_INSIEME) : NOTA_ESAURITA;
  return undefined;
}

/** Esito della richiesta di riesame (202): il lavoro parte in secondo piano, qui non e ancora finito. */
export function testoRiesame(r: { new: boolean; state: string }): string {
  if (r.state === "fallito" || r.state === "scartato") return "Attenzione: l'ultimo riesame non è riuscito. Il sistema riprova da solo al prossimo giro; intanto puoi usare «Cerca slot».";
  if (r.state === "completato") return "Il riesame di questo giro è già stato fatto e da allora turni e veicoli non sono cambiati. Premi «Aggiorna le occorrenze» per vedere l'esito. Una richiesta arrivata dopo viene esaminata al prossimo giro: per un risultato subito usa «Cerca slot».";
  if (!r.new) return "Un riesame della sede è già in corso. Tra qualche minuto premi «Aggiorna le occorrenze».";
  return "Riesame chiesto: il sistema ricontrolla le occorrenze in attesa della sede e prepara delle proposte, senza confermare nulla. Tra qualche minuto premi «Aggiorna le occorrenze».";
}
export const SCADENZA: Record<"nei_termini" | "a_rischio" | "scaduta", string> = { nei_termini: "nei termini", a_rischio: "vicina (!)", scaduta: "superata (!)" };

export const AVVISO_PROPOSTA = "Questa è solo una proposta: non è ancora una visita. Diventa una visita solo dopo la conferma del server.";
export const AVVISO_ALTRE_DATE = "Le date alternative sono solo un'indicazione e non si confermano da qui: la data di una prestazione non cambia dopo la creazione della richiesta. Per spostarla serve una nuova richiesta con la nuova data.";
export const TESTO_ATTESA = "Attendi la risposta del server: nessuna visita è stata ancora creata.";

const VIOLAZIONE: Record<string, string> = { ...Object.fromEntries(Object.entries(SCARTO).map(([k, v]) => [k, `non è più possibile: ${v}`])), conflitto: "non è più possibile: la risorsa è stata presa da un'altra conferma" };
export const testoViolazione = (codice: string) => VIOLAZIONE[codice] ?? "non è più possibile con lo stato attuale del calendario";

const PER_422: Record<string, string> = {
  verifica_paziente_mancante: "Manca la verifica col paziente per almeno una visita, nuova o ritardata.",
  verifica_paziente_negativa: "Un paziente non ha accettato: togli la sua occorrenza dalla selezione o, se è una visita ritardata, scegli un'altra proposta.",
  verifica_paziente_fuori_finestra: "L'ora di una verifica è fuori dalla finestra ammessa: al massimo 72 ore fa e non nel futuro. Per una visita ritardata il paziente va sentito dopo aver visto la proposta con il nuovo orario.",
  selezione_non_valida: "La selezione non corrisponde alla proposta: aggiorna la proposta e riprova.",
};

/** Testo di un errore della ricerca o della conferma. Nessun valore ricevuto viene riportato. */
export function testoErrorePian(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  if (p.stato === 412) return "Errore: la proposta è cambiata dopo che l'hai letta. Nessuna visita è stata creata: usa «Aggiorna proposta» e controlla di nuovo.";
  if (p.stato === 428) return "Errore: manca la versione della proposta. Usa «Aggiorna proposta» e riprova.";
  if (p.stato === 404) return "Errore: la proposta o l'occorrenza non è più disponibile. Torna alla richiesta e cerca di nuovo.";
  if (p.stato === 409) {
    if (p.code === "proposta_gia_confermata") return "Errore: questa proposta è già stata confermata. Aggiorna la richiesta per vedere le visite.";
    if (p.code === "proposta_superata") return "Errore: la proposta è superata (scaduta dopo 15 minuti, già confermata o l'occorrenza non è più da pianificare). Nessuna visita è stata creata: usa «Aggiorna proposta» o cerca di nuovo.";
    if (p.code === "proposta_non_valida") return "Errore: il server ha ricontrollato la proposta e non è più valida. Nessuna visita è stata creata, nemmeno per le occorrenze che vanno ancora bene.";
    if (p.code === "occorrenza_gia_confermata") return "Errore: una occorrenza è già stata confermata con un'altra proposta. Nessuna visita è stata creata: aggiorna la richiesta.";
    if (p.code === "occorrenza_non_pianificabile") return "Errore: una occorrenza non è più da pianificare. Nessuna visita è stata creata: aggiorna la richiesta.";
    if (p.code === "cambio_mezzo_da_approvare") return "Errore: con questa proposta un operatore cambierebbe veicolo durante il turno e serve la tua approvazione. Nessuna visita è stata creata: chiudi l'anteprima, cerca gli slot di quella sola data e usa «Cambia a mano»: lì puoi scegliere un altro veicolo o approvare il cambio.";
    if (p.code === "richiesta_non_urgente") return "Errore: questa richiesta non è più urgente. Aggiorna la richiesta e cerca di nuovo.";
    if (p.code === "conflitto_concorrente") return "Errore: un'altra conferma sta usando le stesse risorse. Nessuna visita è stata creata: riprova tra poco.";
    if (p.code === "chiave_riutilizzata") return "Errore: questo invio non coincide con uno precedente già registrato. Usa «Aggiorna proposta» e riprova.";
    return "Errore: lo stato è cambiato nel frattempo. Nessuna visita è stata creata: usa «Aggiorna proposta».";
  }
  if (p.stato === 422) {
    const t = p.campi.map((c) => PER_422[c.codice]).find(Boolean) ?? PER_422[p.code];
    return t ? `Errore: ${t}` : "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  }
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}
/** La proposta va riletta (412, 409 o 428): compare «Aggiorna proposta». */
export const serveAggiornare = (p: Problema) => p.code !== "cambio_mezzo_da_approvare" && ([409, 412, 428].includes(p.stato) || p.code === "selezione_non_valida");
