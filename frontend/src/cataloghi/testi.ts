// Testi dell'interfaccia «Cataloghi» (W-CFG-007): italiano semplice, nessun codice tecnico verso l'utente.
import type { Esito, EventoCatalogo } from "./api";

const CAMPI: Record<string, string> = {
  qualifica_non_disponibile: "Una delle qualifiche scelte è disattivata o non esiste più. Scegli solo qualifiche attive, poi riprova.",
  tipo_dotazione_non_disponibile: "Uno dei tipi di dotazione scelti è disattivato o non esiste più. Scegli solo tipi attivi, poi riprova.",
  ruolo_duplicato: "La stessa qualifica compare due volte tra i ruoli. Usa una riga sola e indica il numero di operatori.",
  dotazione_duplicata: "La stessa dotazione compare due volte con lo stesso ruolo. Tienine una sola.",
  ruolo_dotazione_non_in_revisione: "Una dotazione è legata a un ruolo che non c'è tra i ruoli richiesti. Aggiungi il ruolo o togli il legame.",
};

/** Testo per un esito non riuscito di una scrittura (il server non ha eseguito nulla). */
export function testoErrore(e: Exclude<Esito<unknown>, { tipo: "ok" }>): string {
  switch (e.tipo) {
    case "scaduta":
      return "La sessione è scaduta. Accedi di nuovo.";
    case "negato":
      return "Il tuo accesso non consente questa modifica. La pagina resta in sola lettura.";
    case "non_trovato":
      return "Questo elemento non esiste più. Abbiamo ricaricato l'elenco.";
    case "codice_esistente":
      return "Questo codice è già usato da un altro elemento. Scegline uno diverso.";
    case "versione":
      return "Qualcun altro ha cambiato questo elemento mentre lo modificavi. Abbiamo ricaricato i dati: controlla quelli attuali e, se serve, riprova.";
    case "non_valido": {
      const noti = [...new Set(e.errori.flatMap((x) => (CAMPI[x.code] ? [CAMPI[x.code] as string] : [])))];
      return noti.length > 0 ? noti.join(" ") : "Il server ha rifiutato i dati. Controlla codice, nome e valori, poi riprova.";
    }
    case "rete":
      return "Server non raggiungibile: la modifica non è stata salvata. Riprova tra poco.";
    case "errore":
      return `Risposta inattesa del server (${e.codice}): la modifica non è stata salvata.`;
  }
}

export const AZIONI: Record<EventoCatalogo["action"], string> = {
  creato: "Creato",
  rinominato: "Rinominato",
  disattivato: "Disattivato",
  riattivato: "Riattivato",
  nuova_revisione: "Nuova revisione",
};

export function quando(iso: string, fuso?: string): string {
  try {
    return new Date(iso).toLocaleString("it-IT", { ...(fuso ? { timeZone: fuso } : {}), dateStyle: "short", timeStyle: "short" });
  } catch {
    return iso;
  }
}
