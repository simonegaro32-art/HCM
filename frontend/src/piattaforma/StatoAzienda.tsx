// Impostazioni avanzate di un'azienda (UI-GP-02, W-CFG-009): disattivazione e riattivazione. Azione rara, fuori
// dall'elenco principale: si apre da un pulsante della riga e chiede motivo e conferma esplicita (il codice
// dell'azienda riscritto). Il server e autoritativo: lo stato nuovo si mostra solo dopo la sua risposta.
import { useState, type FormEvent } from "react";
import type { Azienda, ClienteGp, Esito, MotivoStato } from "./api";

type MotivoDisattivazione = "richiesta_cliente" | "fine_rapporto" | "sospetta_compromissione" | "inadempimento_contrattuale" | "altro_motivo_documentato";
type MotivoRiattivazione = "richiesta_cliente" | "rapporto_ripreso" | "compromissione_risolta" | "disattivazione_errata";

// Elenchi chiusi del contratto (provvisori, da confermare col titolare: record W-CFG-009).
export const MOTIVI_DISATTIVAZIONE: { valore: MotivoDisattivazione; etichetta: string }[] = [
  { valore: "richiesta_cliente", etichetta: "Richiesta dell'azienda cliente" },
  { valore: "fine_rapporto", etichetta: "Fine del rapporto" },
  { valore: "sospetta_compromissione", etichetta: "Sospetta compromissione degli accessi" },
  { valore: "inadempimento_contrattuale", etichetta: "Inadempimento contrattuale" },
  { valore: "altro_motivo_documentato", etichetta: "Altro motivo documentato" },
];
export const MOTIVI_RIATTIVAZIONE: { valore: MotivoRiattivazione; etichetta: string }[] = [
  { valore: "richiesta_cliente", etichetta: "Richiesta dell'azienda cliente" },
  { valore: "rapporto_ripreso", etichetta: "Rapporto ripreso" },
  { valore: "compromissione_risolta", etichetta: "Compromissione risolta" },
  { valore: "disattivazione_errata", etichetta: "Disattivazione fatta per errore" },
];

export const MSG_409_STATO = "Attenzione: lo stato dell'azienda è cambiato nel frattempo. L'elenco è stato ricaricato: controlla lo stato e riprova.";
const ERRORI: Record<"limite" | "errore" | "rete" | "non_valido", string> = {
  limite: "Attenzione: troppe richieste. Attendi qualche minuto e riprova.",
  errore: "Errore: il servizio non è disponibile in questo momento. Riprova tra poco.",
  rete: "Attenzione: server non raggiungibile. Controlla la connessione e riprova. Lo stato dell'azienda non è cambiato.",
  non_valido: "Errore: il codice di conferma non corrisponde o il motivo non è valido. Controllali e riprova.",
};

/** Confronto locale come quello del server (NFKC, minuscole, spazi ai bordi): decide comunque il server. */
const norm = (s: string) => s.normalize("NFKC").toLowerCase().trim();

export default function StatoAzienda({ cliente, azienda, scaduta, suFatto, suConflitto, suAnnulla }: {
  cliente: ClienteGp;
  azienda: Azienda;
  scaduta: (e: Esito<unknown>) => boolean;
  suFatto: (aggiornata: Azienda) => void;
  suConflitto: () => void;
  suAnnulla: () => void;
}) {
  const disattiva = azienda.status === "attivo";
  const motivi = disattiva ? MOTIVI_DISATTIVAZIONE : MOTIVI_RIATTIVAZIONE;
  const [motivo, setMotivo] = useState("");
  const [conferma, setConferma] = useState("");
  const [inCorso, setInCorso] = useState(false);
  const [messaggio, setMessaggio] = useState<string | undefined>();
  const codiceGiusto = norm(conferma) === norm(azienda.code);
  const verbo = disattiva ? "Disattiva" : "Riattiva";

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (inCorso || !motivo || !codiceGiusto) return;
    setInCorso(true);
    setMessaggio(undefined);
    const e = await cliente.cambiaStato(azienda.id, azienda.version, { active: !disattiva, reason_code: motivo as MotivoStato, confirm_code: conferma.trim() });
    setInCorso(false);
    if (scaduta(e)) return;
    if (e.tipo === "ok") suFatto(e.dati);
    else if (e.tipo === "conflitto") suConflitto(); // versione vecchia: chi apre il modulo ricarica e lo chiude
    else if (e.tipo !== "scaduta") setMessaggio(ERRORI[e.tipo]);
  }

  return (
    <form className="modulo sezione" onSubmit={(ev) => void invia(ev)} aria-labelledby="titolo-stato">
      <h2 id="titolo-stato">Impostazioni avanzate di {azienda.code}: {disattiva ? "disattivazione" : "riattivazione"}</h2>
      <p>Stato attuale: <strong>{disattiva ? "Attiva" : "Disattivata"}</strong>.</p>
      {disattiva ? (
        <ul>
          <li>Nessuno dell'azienda può più accedere: tutte le sessioni, sul web e sui telefoni, si chiudono subito.</li>
          <li>Si fermano i lavori automatici dell'azienda e i link agli allegati smettono di funzionare.</li>
          <li>I dati restano conservati; le regole di conservazione continuano ad applicarsi.</li>
          <li>Se in seguito la riattivi, tutti dovranno accedere di nuovo.</li>
        </ul>
      ) : (
        <ul>
          <li>Le persone dell'azienda potranno accedere di nuovo, con un nuovo accesso: le sessioni di prima non tornano valide.</li>
          <li>I lavori automatici dell'azienda ripartono.</li>
        </ul>
      )}
      {messaggio && <p role="alert" className={`messaggio ${messaggio.startsWith("Attenzione") ? "attenzione" : "errore"}`}>{messaggio}</p>}
      <div className="campo">
        <label htmlFor="gp-motivo">Motivo</label>
        <select id="gp-motivo" value={motivo} onChange={(ev) => setMotivo(ev.target.value)} required>
          <option value="">Scegli il motivo</option>
          {motivi.map((m) => <option key={m.valore} value={m.valore}>{m.etichetta}</option>)}
        </select>
      </div>
      <div className="campo">
        <label htmlFor="gp-conferma">Per confermare, riscrivi il codice dell'azienda ({azienda.code})</label>
        <input id="gp-conferma" type="text" value={conferma} onChange={(ev) => setConferma(ev.target.value)} autoComplete="off" spellCheck={false} maxLength={128} required />
      </div>
      <div className="azioni">
        <button type="submit" className="primaria" disabled={inCorso || !motivo || !codiceGiusto}>
          {inCorso ? `${verbo === "Disattiva" ? "Disattivazione" : "Riattivazione"} in corso…` : `${verbo} l'azienda ${azienda.code}`}
        </button>
        <button type="button" disabled={inCorso} onClick={suAnnulla}>Annulla</button>
      </div>
    </form>
  );
}
