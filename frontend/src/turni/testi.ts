// Testi della pagina «Turni»: italiano semplice. «Turno» = orario di lavoro di un operatore in un giorno; «pausa» = sosta
// dentro un intervallo di lavoro. Gli errori dicono cosa fare, senza codici tecnici e senza nomi.
import type { Problema } from "../operatori/api";

const PER_CODICE: Record<string, string> = {
  turno_non_disponibile: "Questo turno non è più disponibile in questa sede. Ricarica il calendario.",
  operatore_non_disponibile: "Quel giorno l'operatore non lavora per questa sede. Controlla i trasferimenti.",
  turno_esistente: "Per questo giorno c'è già un turno, inserito da un'altra persona. Ricarica il calendario e modificalo.",
  revisione_superata: "Il turno è stato modificato da un'altra persona nel frattempo. Ricarica il calendario e riprova.",
  sede_non_effettiva: "In quegli orari l'operatore è trasferito in un'altra sede. Cambia gli orari o controlla i trasferimenti.",
  operatore_non_attivo: "L'operatore non è attivo: non si possono inserire turni.",
  giorno_non_ammesso: "Si possono inserire turni solo da oggi in avanti.",
  finestra_non_valida: "Il periodo del calendario non è valido. Ricarica la pagina.",
  fine_prima_inizio: "In una riga la fine non è dopo l'inizio.",
  lavori_sovrapposti: "Due intervalli di lavoro si sovrappongono.",
  pause_sovrapposte: "Due pause si sovrappongono.",
  pausa_fuori_lavoro: "Una pausa deve stare dentro un intervallo di lavoro.",
  pausa_al_bordo: "Una pausa non può iniziare o finire insieme al lavoro: in quel caso cambia l'orario di lavoro.",
  ora_inesistente: "Quell'ora non esiste quel giorno per il passaggio all'ora legale.",
  // import da Excel (W-STA-003)
  file_non_xlsx: "Il file non è un foglio Excel (.xlsx). Salvalo come «Cartella di lavoro Excel» e riprova.",
  file_danneggiato: "Il file è danneggiato o non si riesce a leggere. Salvalo di nuovo da Excel e riprova.",
  file_con_macro: "Il file contiene macro: non è ammesso. Salvalo come .xlsx senza macro e riprova.",
  file_troppo_grande: "Il file è troppo grande (al massimo 2 MB).",
  troppe_righe: "Il file ha troppe righe (al massimo 5.000).",
  intestazione_mancante: "Nella prima riga mancano i nomi delle colonne: Codice operatore, Data, Inizio, Fine (e Tipo). Parti dal modello.",
  file_vuoto: "Il file non contiene turni.",
  importazione_non_disponibile: "Questa importazione non è più disponibile. Carica di nuovo il file.",
  anteprima_superata: "I turni della sede sono cambiati dopo l'anteprima (o c'è un'anteprima più recente). Carica di nuovo il file.",
  anteprima_scaduta: "L'anteprima è scaduta (vale 24 ore). Carica di nuovo il file.",
  import_con_errori: "Il file ha righe con errori: correggile e caricalo di nuovo.",
  formato_cambiato: "Il formato scelto è stato modificato da un'altra persona. Ricarica la pagina per vedere la versione nuova e riprova.",
  formato_non_disponibile: "Il formato scelto non è più disponibile (disattivato o cambiato). Ricarica la pagina e scegline un altro.",
  rimozioni_da_accettare: "Alcuni operatori perdono turni: conferma di averlo letto spuntando la casella.",
};

/** Errori di una riga del file (anteprima dell'import), in parole semplici. */
export const ERRORI_RIGA: Record<string, string> = {
  codice_mancante: "manca il codice dell'operatore",
  operatore_sconosciuto: "codice non trovato tra gli operatori della sede in quel giorno",
  operatore_non_attivo: "l'operatore non è attivo",
  data_non_valida: "data non valida (usa AAAA-MM-GG o GG/MM/AAAA)",
  fuori_periodo: "la data è fuori dal periodo scelto",
  ora_non_valida: "ora non valida (usa HH:MM)",
  ora_inesistente: "ora che non esiste per il passaggio all'ora legale",
  tipo_non_valido: "il tipo deve essere «lavoro» o «pausa»",
  formula_non_ammessa: "contiene una formula: incolla i valori",
  troppi_segmenti: "troppe righe per lo stesso operatore e giorno (al massimo 12)",
  sede_non_effettiva: "in quegli orari l'operatore lavora per un'altra sede",
  fine_prima_inizio: "la fine non è dopo l'inizio",
  lavori_sovrapposti: "si sovrappone a un altro intervallo di lavoro",
  pause_sovrapposte: "si sovrappone a un'altra pausa",
  pausa_fuori_lavoro: "la pausa non sta dentro un intervallo di lavoro",
  pausa_al_bordo: "la pausa inizia o finisce insieme al lavoro",
};

export function testoProblema(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente di gestire i turni di questa sede.";
  const campo = p.stato === 422 ? p.campi.map((c) => {
    const testo = PER_CODICE[c.codice];
    const riga = /^segments\.(\d+)$/.exec(c.campo);
    return testo && riga ? `${testo} (riga ${Number(riga[1]) + 1})` : testo;
  }).find(Boolean) : undefined;
  if (campo) return `Errore: ${campo}`;
  const noto = PER_CODICE[p.code];
  if (noto) return `Errore: ${noto}`;
  if (p.stato === 422) return "Errore: gli orari inseriti non sono validi. Controllali e riprova.";
  if (p.stato === 404) return "Errore: l'elemento non è più disponibile. Ricarica il calendario.";
  if (p.stato === 409) return "Errore: la situazione è cambiata nel frattempo. Ricarica il calendario e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

export const TESTO_RETE = (azione: string) => `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;
