// Catalogo dei testi dei parametri (W-CFG-004, HCM-09 UI-CFG-03): etichetta, unita e spiegazione in italiano
// semplice. Le chiavi sono quelle del contratto del backend; un test verifica che ognuna abbia la sua voce.
// Nessun valore suggerito e nessuna simulazione (HCM-09 §8): solo descrizioni.
export interface Etichetta {
  etichetta: string;
  spiegazione: string;
}

export const ETICHETTE: Readonly<Record<string, Etichetta>> = {
  travel_buffer_enabled: {
    etichetta: "Margine di viaggio attivo",
    spiegazione: "Se attivo, al tempo di viaggio stimato si aggiunge un margine di sicurezza.",
  },
  travel_buffer_percent: {
    etichetta: "Margine di viaggio in percentuale",
    spiegazione: "Percentuale che si aggiunge al tempo di viaggio stimato.",
  },
  travel_buffer_min_minutes: {
    etichetta: "Margine di viaggio minimo",
    spiegazione: "Il margine aggiunto al viaggio non è mai più corto di questo tempo. Non può superare il margine massimo.",
  },
  travel_buffer_max_minutes: {
    etichetta: "Margine di viaggio massimo",
    spiegazione: "Il margine aggiunto al viaggio non è mai più lungo di questo tempo. Non può essere inferiore al margine minimo.",
  },
  intermediate_return_threshold_minutes: {
    etichetta: "Soglia per il rientro intermedio",
    spiegazione: "Tempo libero tra due visite oltre il quale si considera un rientro intermedio in sede.",
  },
  delay_tolerance_minutes: {
    etichetta: "Tolleranza sul ritardo",
    spiegazione: "Minuti di ritardo oltre i quali parte l'avviso di ritardo. Un conflitto reale resta comunque visibile.",
  },
  gps_stale_minutes: {
    etichetta: "Posizione considerata vecchia dopo",
    spiegazione: "Minuti senza una nuova posizione dell'operatore oltre i quali la posizione non è più considerata aggiornata. L'ultima posizione resta comunque visibile.",
  },
  plan_check_d1_time: {
    etichetta: "Orario del controllo del giorno prima",
    spiegazione: "Ora alla quale il piano del giorno successivo viene controllato.",
  },
  plan_check_prestart_time: {
    etichetta: "Orario del controllo prima dell'inizio",
    spiegazione: "Ora del controllo del piano il mattino stesso, prima che inizino le visite.",
  },
  vehicle_preparation_minutes: {
    etichetta: "Tempo di preparazione del mezzo",
    spiegazione: "Minuti tra la riconsegna di un mezzo e il suo nuovo utilizzo. Con 0 il mezzo si può riusare subito.",
  },
  pending_review_minutes: {
    etichetta: "Intervallo di riesame delle richieste in sospeso",
    spiegazione: "Ogni quanti minuti si riesaminano le richieste ancora in sospeso, oltre al riesame automatico dopo ogni evento e a quello manuale.",
  },
  urgent_max_delay_minutes: {
    etichetta: "Ritardo massimo per un'urgenza",
    spiegazione: "Di quanti minuti, al massimo, un'urgenza può far cominciare più tardi una visita già confermata. Ogni ritardo va prima concordato con il paziente.",
  },
};

export interface Descrizione extends Etichetta {
  /** Falso per una chiave non presente nel catalogo: la pagina la mostra in sola lettura. */
  nota: boolean;
}

/** Testi di una chiave; per una chiave ignota un testo neutro (la chiave e mostrata come testo semplice). */
export function descrivi(chiave: string): Descrizione {
  const e = Object.hasOwn(ETICHETTE, chiave) ? ETICHETTE[chiave] : undefined;
  if (e) return { ...e, nota: true };
  return {
    etichetta: "Parametro non ancora descritto",
    spiegazione: "Questo parametro non ha ancora una descrizione in questa versione dell'hub. Si può solo consultare.",
    nota: false,
  };
}

/** Unita in parole (le unita del contratto sono codici tecnici). */
export function unitaInParole(unita: string | null | undefined, valore?: number): string {
  if (unita === "percent") return "%";
  if (unita === "minutes") return valore === 1 ? "minuto" : "minuti";
  return "";
}
