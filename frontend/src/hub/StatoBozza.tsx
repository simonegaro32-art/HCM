// Riga discreta che dice se la bozza e al sicuro. Non interrompe chi scrive: solo i problemi vengono annunciati.
import { oraSede } from "../richieste/pianModello";
import type { StatoBozza as Stato } from "./useBozza";

const ERRORI = {
  rete: "Attenzione: la bozza non è salvata sul server. Riproviamo alla prossima modifica.",
  campo: "Attenzione: la bozza non è salvata perché un campo contiene lettere o simboli non previsti.",
  limite: "Attenzione: hai troppe bozze, questa non viene salvata. Scarta quelle vecchie in «Bozze».",
  altra_finestra: "Attenzione: questa bozza è stata cambiata o eliminata in un'altra finestra. Qui il salvataggio automatico è fermo.",
} as const;

export default function StatoBozza({ stato, fuso }: { stato: Stato; fuso: string }) {
  if (stato.t === "nulla") return null;
  if (stato.t === "errore") return <p role="status" className="messaggio attenzione">{ERRORI[stato.motivo]}</p>;
  return <p className="aiuto">{stato.t === "salvo" ? "Salvataggio della bozza…" : `Bozza salvata alle ${oraSede(stato.quando, fuso)}: la vedi solo tu e non riserva nulla.`}</p>;
}
