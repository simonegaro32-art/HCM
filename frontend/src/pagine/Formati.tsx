// Pagina «Formati Excel» (W-CFG-008, HCM-09 UI-CFG-05, DEC-79): i formati propri dell'azienda per importare i turni
// senza rifare il file sul modello standard. Due strutture: «una riga per intervallo» (colonne di codice, data, inizio,
// fine e tipo) e «calendario» (una riga per operatore, una colonna per giorno, celle come «08:00-14:00 (10:00-10:20)»).
// Scrivono Direzione e Amministrativo con delega su tutte le sedi (DEC-67): al primo 403 la pagina passa in sola lettura.
// Ogni modifica usa If-Match con la revisione letta (`revision`, cresce a ogni modifica); cambiare la struttura crea una nuova versione e i turni già importati
// restano legati a quella usata. Nessun «salvato» prima della risposta del server.
import { NOMI } from "../testi/parole";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import type { Esito } from "../operatori/api";
import { creaFormato, elencoFormati, modificaFormato, type Definizione, type Formato } from "../turni/formati_api";

interface Props {
  client: Client;
  profilo: Profilo;
  sessioneScaduta(): void;
}

type Bozza = {
  id?: string;
  nome: string;
  layout: "righe" | "calendario";
  // righe
  primaRiga: string;
  codice: string;
  data: string;
  inizio: string;
  fine: string;
  tipo: string;
  lavoro: string;
  pausa: string;
  // calendario
  rigaDate: string;
  primoGiorno: string;
  ultimoGiorno: string;
  riposo: string;
};

const NUOVA: Bozza = {
  nome: "", layout: "righe", primaRiga: "2", codice: "A", data: "B", inizio: "C", fine: "D", tipo: "E", lavoro: "lavoro", pausa: "pausa",
  rigaDate: "1", primoGiorno: "B", ultimoGiorno: "H", riposo: "R, riposo",
};

const ERRORI: Record<string, string> = {
  formato_esistente: "Esiste già un formato con questo nome.",
  formato_non_disponibile: "Il formato non è più disponibile. Ricarica la pagina.",
};

const lista = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);
const lettera = (v: string) => v.trim().toUpperCase();

function daFormato(f: Formato): Bozza {
  const d = f.definition;
  if (d.layout === "righe") {
    return {
      ...NUOVA, id: f.id, nome: f.name, layout: "righe", primaRiga: String(d.first_data_row), codice: d.operator_code, data: d.date,
      inizio: d.start, fine: d.end, tipo: d.kind ?? "", lavoro: (d.work_values ?? []).join(", "), pausa: (d.break_values ?? []).join(", "),
    };
  }
  return {
    ...NUOVA, id: f.id, nome: f.name, layout: "calendario", codice: d.operator_code, rigaDate: String(d.date_row), primoGiorno: d.first_day_column,
    ultimoGiorno: d.last_day_column, primaRiga: String(d.first_data_row), riposo: (d.empty_values ?? []).join(", "),
  };
}

function definizione(b: Bozza): Definizione {
  if (b.layout === "righe") {
    return {
      layout: "righe", first_data_row: Number(b.primaRiga), operator_code: lettera(b.codice), date: lettera(b.data), start: lettera(b.inizio),
      end: lettera(b.fine), kind: b.tipo.trim() ? lettera(b.tipo) : null, work_values: lista(b.lavoro), break_values: lista(b.pausa),
    };
  }
  return {
    layout: "calendario", operator_code: lettera(b.codice), date_row: Number(b.rigaDate), first_day_column: lettera(b.primoGiorno),
    last_day_column: lettera(b.ultimoGiorno), first_data_row: Number(b.primaRiga), empty_values: lista(b.riposo),
  };
}

function descrizione(f: Formato): string {
  const d = f.definition;
  return d.layout === "righe"
    ? `Una riga per intervallo: codice in ${d.operator_code}, data in ${d.date}, dalle ${d.start} alle ${d.end}${d.kind ? `, tipo in ${d.kind}` : ""}; dati dalla riga ${d.first_data_row}`
    : `Calendario: codice in ${d.operator_code}, date nella riga ${d.date_row} da ${d.first_day_column} a ${d.last_day_column}; operatori dalla riga ${d.first_data_row}`;
}

function Lettera({ id, etichetta, valore, suCambio, facoltativa }: { id: string; etichetta: string; valore: string; suCambio: (v: string) => void; facoltativa?: boolean }) {
  return (
    <div className="campo">
      <label htmlFor={id}>{etichetta}</label>
      <input id={id} value={valore} maxLength={3} size={4} pattern="[A-Za-z]{1,3}" autoComplete="off" required={!facoltativa} onChange={(e) => suCambio(e.target.value)} />
    </div>
  );
}

function Numero({ id, etichetta, valore, suCambio }: { id: string; etichetta: string; valore: string; suCambio: (v: string) => void }) {
  return (
    <div className="campo">
      <label htmlFor={id}>{etichetta}</label>
      <input id={id} type="number" min={1} max={60} value={valore} required onChange={(e) => suCambio(e.target.value)} />
    </div>
  );
}

export default function Formati({ client, profilo, sessioneScaduta }: Props) {
  const tenantId = profilo.tenant_id;
  const id = useId();
  const [formati, setFormati] = useState<Formato[] | undefined>();
  const [errore, setErrore] = useState<string | undefined>();
  const [esito, setEsito] = useState<string | undefined>();
  const [bozza, setBozza] = useState<Bozza | undefined>();
  const [negato, setNegato] = useState(false);
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  const puoScrivere = (profilo.role === "direzione" || profilo.role === "amministrativo") && !negato;

  const carica = useCallback(async (segnale?: AbortSignal) => {
    const e = await elencoFormati(client, tenantId, segnale);
    if (segnale?.aborted || !viva.current) return;
    if (e.tipo === "ok") return setFormati(e.dati);
    if (e.tipo === "scaduta") sessioneScaduta();
    setErrore(e.tipo === "rete" ? "Errore: server non raggiungibile. Riprova tra poco." : e.tipo === "problema" && e.problema.stato === 403 ? "Errore: il tuo accesso non consente di vedere i formati Excel." : "Errore: risposta inattesa del server.");
  }, [client, tenantId, sessioneScaduta]);

  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    void carica(c.signal);
    return () => { viva.current = false; c.abort(); };
  }, [carica]);

  /** Esito di una scrittura: true se riuscita. */
  async function dopo(e: Esito<Formato>, ok: string): Promise<boolean> {
    if (!viva.current) return false;
    if (e.tipo === "ok") {
      setEsito(ok);
      await carica();
      return true;
    }
    if (e.tipo === "scaduta") { sessioneScaduta(); return false; }
    if (e.tipo === "rete") { setErrore("Errore: server non raggiungibile. Non è stato salvato nulla: riprova tra poco."); return false; }
    const p = e.problema;
    if (p.stato === 403) {
      setNegato(true);
      setBozza(undefined);
      setErrore("Errore: il tuo accesso non consente di modificare i formati. Serve la Direzione o la delega di configurazione su tutte le sedi.");
    } else if (p.stato === 412 || p.stato === 428) {
      setBozza(undefined);
      await carica();
      setErrore("Attenzione: il formato è stato modificato da un'altra persona. Ho ricaricato l'elenco: riapri il formato e riprova.");
    } else {
      const codici = [p.code, ...p.campi.map((c) => c.codice)];
      const noto = codici.map((c) => ERRORI[c]).find(Boolean);
      setErrore(`Errore: ${noto ?? "controlla i campi: lettere di colonna da A a ZZZ, colonne diverse tra loro, al massimo 62 giorni, righe dei dati dopo quella delle date, valori di lavoro e pausa diversi."}`);
    }
    return false;
  }

  async function salva(ev: FormEvent) {
    ev.preventDefault();
    if (!bozza || !formati) return;
    setErrore(undefined);
    setEsito(undefined);
    setInvio(true);
    const def = definizione(bozza);
    const attuale = formati.find((f) => f.id === bozza.id);
    const e = attuale
      ? await modificaFormato(client, tenantId, attuale, { name: bozza.nome.trim(), definition: def })
      : await creaFormato(client, tenantId, bozza.nome.trim(), def);
    setInvio(false);
    if (await dopo(e, attuale ? `Fatto: formato «${bozza.nome.trim()}» salvato.` : `Fatto: formato «${bozza.nome.trim()}» creato.`)) setBozza(undefined);
  }

  async function attiva(f: Formato, attivo: boolean) {
    setErrore(undefined);
    setEsito(undefined);
    setInvio(true);
    const e = await modificaFormato(client, tenantId, f, { active: attivo });
    setInvio(false);
    await dopo(e, attivo ? `Fatto: «${f.name}» di nuovo disponibile per l'import.` : `Fatto: «${f.name}» disattivato, non si può più scegliere per l'import.`);
  }

  const cambia = (campo: keyof Bozza) => (v: string) => setBozza((b) => (b ? { ...b, [campo]: v } : b));
  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h2 id={`${id}-titolo`}>{NOMI.formati}</h2>
      <p>
        Se i turni arrivano in un foglio Excel già vostro, qui si dice al sistema dove trovare i dati: poi, nella pagina «Turni», si sceglie il formato e si carica il file così com'è.
        Il formato vale per tutte le sedi. Cambiare la struttura crea una nuova versione: i turni già importati restano legati a quella usata.
      </p>
      <Messaggio testo={errore} />
      <Messaggio testo={esito} tipo="ok" />
      {formati === undefined && !errore && <p role="status">Caricamento dei formati…</p>}
      {formati && formati.length === 0 && <p>Nessun formato proprio: per ora si usa il modello standard della pagina «Turni».</p>}
      {formati && formati.length > 0 && (
        <table>
          <caption>Formati dell'azienda</caption>
          <thead><tr><th scope="col">Nome</th><th scope="col">Dove sono i dati</th><th scope="col">Versione</th><th scope="col">Stato</th>{puoScrivere && <th scope="col">Azioni</th>}</tr></thead>
          <tbody>
            {formati.map((f) => (
              <tr key={f.id}>
                <td>{f.name}</td>
                <td>{descrizione(f)}</td>
                <td>{f.version}</td>
                <td>{f.active ? "attivo" : "disattivato"}</td>
                {puoScrivere && (
                  <td>
                    <button type="button" aria-label={`Modifica ${f.name}`} disabled={invio} onClick={() => { setErrore(undefined); setEsito(undefined); setBozza(daFormato(f)); }}>Modifica</button>{" "}
                    <button type="button" aria-label={`${f.active ? "Disattiva" : "Riattiva"} ${f.name}`} disabled={invio} onClick={() => void attiva(f, !f.active)}>{f.active ? "Disattiva" : "Riattiva"}</button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {puoScrivere && formati && !bozza && (
        <div className="azioni">
          <button type="button" onClick={() => { setErrore(undefined); setEsito(undefined); setBozza({ ...NUOVA }); }}>Nuovo formato</button>
        </div>
      )}
      {bozza && (
        <form onSubmit={(e) => void salva(e)} aria-labelledby={`${id}-modulo`}>
          <h3 id={`${id}-modulo`}>{bozza.id ? "Modifica formato" : "Nuovo formato"}</h3>
          <div className="campo">
            <label htmlFor={`${id}-nome`}>Nome del formato</label>
            <input id={`${id}-nome`} value={bozza.nome} maxLength={80} required autoComplete="off" onChange={(e) => cambia("nome")(e.target.value)} />
          </div>
          <fieldset>
            <legend>Com'è fatto il foglio</legend>
            <div className="campo">
              <input id={`${id}-righe`} type="radio" name={`${id}-layout`} checked={bozza.layout === "righe"} onChange={() => cambia("layout")("righe")} />
              <label htmlFor={`${id}-righe`}>Una riga per ogni intervallo di lavoro o pausa</label>
            </div>
            <div className="campo">
              <input id={`${id}-cal`} type="radio" name={`${id}-layout`} checked={bozza.layout === "calendario"} onChange={() => cambia("layout")("calendario")} />
              <label htmlFor={`${id}-cal`}>Calendario: una riga per operatore, una colonna per giorno</label>
            </div>
          </fieldset>
          <p className="aiuto">Indica le lettere delle colonne come in Excel (A, B, … AA) e i numeri delle righe.</p>
          {bozza.layout === "righe" ? (
            <div className="filtri" role="group" aria-label="Colonne e righe">
              <Numero id={`${id}-prima`} etichetta="Prima riga con i dati" valore={bozza.primaRiga} suCambio={cambia("primaRiga")} />
              <Lettera id={`${id}-codice`} etichetta="Colonna codice operatore" valore={bozza.codice} suCambio={cambia("codice")} />
              <Lettera id={`${id}-data`} etichetta="Colonna data" valore={bozza.data} suCambio={cambia("data")} />
              <Lettera id={`${id}-inizio`} etichetta="Colonna inizio" valore={bozza.inizio} suCambio={cambia("inizio")} />
              <Lettera id={`${id}-fine`} etichetta="Colonna fine" valore={bozza.fine} suCambio={cambia("fine")} />
              <Lettera id={`${id}-tipo`} etichetta="Colonna tipo (facoltativa)" valore={bozza.tipo} suCambio={cambia("tipo")} facoltativa />
              <div className="campo">
                <label htmlFor={`${id}-lavoro`}>Parole per «lavoro» (separate da virgola)</label>
                <input id={`${id}-lavoro`} value={bozza.lavoro} autoComplete="off" onChange={(e) => cambia("lavoro")(e.target.value)} />
              </div>
              <div className="campo">
                <label htmlFor={`${id}-pausa`}>Parole per «pausa» (separate da virgola)</label>
                <input id={`${id}-pausa`} value={bozza.pausa} autoComplete="off" onChange={(e) => cambia("pausa")(e.target.value)} />
              </div>
            </div>
          ) : (
            <div className="filtri" role="group" aria-label="Colonne e righe">
              <Lettera id={`${id}-codice`} etichetta="Colonna codice operatore" valore={bozza.codice} suCambio={cambia("codice")} />
              <Numero id={`${id}-rigadate`} etichetta="Riga con le date" valore={bozza.rigaDate} suCambio={cambia("rigaDate")} />
              <Lettera id={`${id}-primo`} etichetta="Colonna del primo giorno" valore={bozza.primoGiorno} suCambio={cambia("primoGiorno")} />
              <Lettera id={`${id}-ultimo`} etichetta="Colonna dell'ultimo giorno" valore={bozza.ultimoGiorno} suCambio={cambia("ultimoGiorno")} />
              <Numero id={`${id}-prima`} etichetta="Prima riga degli operatori" valore={bozza.primaRiga} suCambio={cambia("primaRiga")} />
              <div className="campo">
                <label htmlFor={`${id}-riposo`}>Parole per «riposo» (separate da virgola)</label>
                <input id={`${id}-riposo`} value={bozza.riposo} autoComplete="off" onChange={(e) => cambia("riposo")(e.target.value)} />
              </div>
              <p className="aiuto">Nelle celle: orari come «08:00-14:00»; più intervalli separati da «/»; la pausa tra parentesi, per esempio «08:00-14:00 (10:00-10:20)».</p>
            </div>
          )}
          <div className="azioni">
            <button type="submit" disabled={invio}>{invio ? "Salvataggio…" : "Salva formato"}</button>
            <button type="button" disabled={invio} onClick={() => setBozza(undefined)}>Annulla</button>
          </div>
        </form>
      )}
    </section>
  );
}
