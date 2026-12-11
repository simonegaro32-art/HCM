// Testi di «Logo e nome» (W-CFG-005): italiano semplice, nessun codice tecnico verso l'utente.
import type { Esito } from "./api";

export const LIMITI_LOGO = "Solo file PNG, al massimo 256 KB e 1024×1024 pixel.";

const LOGO: Record<string, string> = {
  logo_non_png: "Il file non è un PNG. Scegli un file PNG.",
  logo_danneggiato: "Il file PNG è danneggiato o non si può leggere. Prova a salvarlo di nuovo o scegli un altro file.",
  logo_troppo_grande: "Il file è troppo grande. Il logo può pesare al massimo 256 KB.",
  logo_dimensioni: "L'immagine è troppo grande. Il logo può misurare al massimo 1024×1024 pixel.",
};

/** Controllo locale prima dell'invio (solo un aiuto: la decisione resta al server). */
export function controllaFile(file: { type: string; size: number }, max: number): string | undefined {
  if (file.type !== "image/png") return LOGO.logo_non_png;
  if (file.size > max) return LOGO.logo_troppo_grande;
  if (file.size === 0) return LOGO.logo_danneggiato;
  return undefined;
}

/** Testo per un esito non riuscito (il server non ha eseguito nulla). */
export function testoErrore(e: Exclude<Esito<unknown>, { tipo: "ok" }>): string {
  switch (e.tipo) {
    case "scaduta":
      return "La sessione è scaduta. Accedi di nuovo.";
    case "negato":
      return "Il tuo accesso non consente questa modifica. La pagina resta in sola lettura.";
    case "versione":
      return "Qualcun altro ha cambiato logo o nome mentre lavoravi. Abbiamo ricaricato i dati: controlla quelli attuali e, se serve, riprova.";
    case "non_valido": {
      const noto = e.errori.find((x) => LOGO[x.code]);
      if (noto) return LOGO[noto.code] as string;
      return e.errori.some((x) => x.field === "display_name") ? "Il nome deve avere da 1 a 120 caratteri." : "Il server ha rifiutato i dati. Controlla il nome o il file, poi riprova.";
    }
    case "non_trovato":
    case "errore":
    case "codice_esistente":
      return "Il server ha risposto in modo inatteso: la modifica non è stata salvata. Riprova tra poco.";
    case "rete":
      return "Server non raggiungibile: la modifica non è stata salvata. Riprova tra poco.";
  }
}
