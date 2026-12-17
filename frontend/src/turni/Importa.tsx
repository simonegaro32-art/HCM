// Importazione dei turni da Excel (UI-RES-05, W-STA-003, DEC-78): modello scaricabile, periodo, file, anteprima con
// errori bloccanti e variazioni, conferma esplicita. Il server è autoritativo: legge il file, valida ogni riga, sostituisce
// tutti i turni della sede nel periodo e conserva lo storico; qui si mostra solo quello che risponde. Il file non viene
// conservato dal server. Chi perde turni è un avviso da confermare con una casella. Il file può seguire il modello standard
// o un formato proprio dell'azienda (W-CFG-008, pagina «Formati Excel»): l'elenco mostra solo i formati attivi.
import { useCallback, useEffect, useId, useRef, useState, type ChangeEvent } from "react";
import { Messaggio } from "../componenti/moduli";
import type { Operatore } from "../operatori/api";
import { oggiSede, piuGiorni } from "../veicoli/calendario";
import { caricaImport, confermaImport, MAX_FILE_BYTE, operatoriSede, scaricaModello, type Importazione } from "./api";
import { elencoFormati, type Formato } from "./formati_api";
import type { ContestoTurni } from "./contesto";
import { ERRORI_RIGA } from "./testi";

const AZIONE: Record<string, string> = { nuovo: "nuovo turno", sostituito: "turno cambiato", tolto: "perde il turno" };

function ore(minuti: number): string {
  return `${Math.floor(minuti / 60)}:${String(minuti % 60).padStart(2, "0")}`;
}

/** Download di un Blob con un nome fisso (l'URL temporaneo si revoca subito dopo). */
function salva(blob: Blob, nome: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = nome;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export default function Importa({ ctx, suConfermato }: { ctx: ContestoTurni; suConfermato: () => void }) {
  const { client, tenantId, siteId, fuso } = ctx;
  const id = useId();
  const oggi = oggiSede(Date.now(), fuso);
  const [da, setDa] = useState(oggi);
  const [a, setA] = useState(() => piuGiorni(oggi, 6));
  const [file, setFile] = useState<File | undefined>();
  const [lavoro, setLavoro] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [esito, setEsito] = useState<string | undefined>();
  const [anteprima, setAnteprima] = useState<Importazione | undefined>();
  const [accetto, setAccetto] = useState(false);
  const [nomi, setNomi] = useState<Map<string, string>>(new Map());
  const [formati, setFormati] = useState<Formato[]>([]);
  const [formato, setFormato] = useState("");
  const inputFile = useRef<HTMLInputElement>(null);
  const titoloAnteprima = useRef<HTMLHeadingElement>(null);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;

  useEffect(() => {
    if (!anteprima || anteprima.changes.length === 0) return;
    const c = new AbortController();
    void operatoriSede(client, tenantId, siteId, c.signal).then((e) => {
      if (c.signal.aborted || e.tipo !== "ok") return; // senza nomi si mostra comunque la riga
      setNomi(new Map(e.dati.items.map((o: Operatore) => [o.id, `${o.first_name} ${o.last_name} (${o.code})`])));
    });
    titoloAnteprima.current?.focus();
    return () => c.abort();
  }, [anteprima, client, tenantId, siteId]);

  const caricaFormati = useCallback(async (segnale?: AbortSignal) => {
    const e = await elencoFormati(client, tenantId, segnale);
    if (segnale?.aborted || e.tipo !== "ok") return; // senza elenco resta il modello standard
    setFormati(e.dati.filter((f) => f.active));
  }, [client, tenantId]);

  useEffect(() => {
    const c = new AbortController();
    void caricaFormati(c.signal);
    return () => c.abort();
  }, [caricaFormati]);

  function nuovoFile(e: ChangeEvent<HTMLInputElement>) {
    setFile(e.target.files?.[0]);
    setAnteprima(undefined);
    setEsito(undefined);
    setErrore(undefined);
  }

  async function modello() {
    setErrore(undefined);
    const e = await scaricaModello(client, tenantId, siteId);
    if (e.tipo === "ok") salva(e.dati, "modello-turni.xlsx");
    else setErrore(ctxRef.current.fallimento(e, "Il download del modello"));
  }

  async function carica() {
    setErrore(undefined);
    setEsito(undefined);
    setAnteprima(undefined);
    setAccetto(false);
    if (!file) return setErrore("Errore: scegli il file Excel da caricare.");
    if (!da || !a) return setErrore("Errore: indica il primo e l'ultimo giorno del periodo.");
    if (file.size > MAX_FILE_BYTE) return setErrore("Errore: il file è troppo grande (al massimo 2 MB).");
    const scelto = formati.find((f) => f.id === formato);
    if (formato && !scelto) return setErrore("Errore: il formato scelto non è più disponibile. Scegline un altro.");
    setLavoro(true);
    const e = await caricaImport(client, tenantId, siteId, da, a, file, scelto);
    setLavoro(false);
    if (e.tipo === "ok") return setAnteprima(e.dati);
    if (e.tipo === "problema" && e.problema.stato === 409 && e.problema.code === "formato_cambiato") {
      await caricaFormati(); // versione nuova del formato: l'elenco si aggiorna, l'utente ricarica il file
      return setErrore("Attenzione: il formato scelto è stato modificato da un'altra persona. Ho aggiornato l'elenco: carica di nuovo il file.");
    }
    if (e.tipo === "problema" && e.problema.stato === 403) return ctxRef.current.suNegato();
    const campo = e.tipo === "problema" ? e.problema.campi[0]?.campo : undefined;
    if (campo === "coverage_end") return setErrore("Errore: il periodo va da 1 a 62 giorni e l'ultimo giorno non può essere prima del primo.");
    if (campo === "coverage_start") return setErrore("Errore: il periodo deve iniziare da oggi in avanti.");
    setErrore(ctxRef.current.fallimento(e, "Il caricamento"));
  }

  async function conferma() {
    if (!anteprima) return;
    setErrore(undefined);
    setLavoro(true);
    const e = await confermaImport(client, tenantId, siteId, anteprima, accetto);
    setLavoro(false);
    if (e.tipo !== "ok") return setErrore(ctxRef.current.fallimento(e, "La conferma"));
    const d = e.dati;
    setAnteprima(undefined);
    setFile(undefined);
    if (inputFile.current) inputFile.current.value = "";
    setEsito(`Fatto: turni importati dal ${d.coverage_start} al ${d.coverage_end}. Nuovi: ${d.new_count}, cambiati: ${d.replaced_count}, tolti: ${d.removed_count}. Le versioni precedenti restano nello storico.`);
    suConfermato();
  }

  const conErrori = anteprima !== undefined && anteprima.error_count > 0;
  const servePermesso = anteprima !== undefined && anteprima.removed_count > 0;
  const tolti = anteprima?.changes.filter((c) => c.action === "tolto") ?? [];
  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`}>Importa turni da Excel</h3>
      <p>
        Il file sostituisce <strong>tutti</strong> i turni della sede nel periodo scelto: chi non compare nel file perde i turni di quei giorni.
        Una riga per intervallo di lavoro o pausa, con codice operatore, data, inizio e fine (ore della sede). Il file non viene conservato.
      </p>
      <div className="azioni">
        <button type="button" onClick={() => void modello()}>Scarica il modello</button>
      </div>
      <div className="filtri" role="group" aria-label="Periodo e file">
        <div className="campo">
          <label htmlFor={`${id}-da`}>Primo giorno</label>
          <input id={`${id}-da`} type="date" value={da} min={oggi} onChange={(e) => { setDa(e.target.value); setAnteprima(undefined); }} required />
        </div>
        <div className="campo">
          <label htmlFor={`${id}-a`}>Ultimo giorno</label>
          <input id={`${id}-a`} type="date" value={a} min={da} onChange={(e) => { setA(e.target.value); setAnteprima(undefined); }} required />
        </div>
        {formati.length > 0 && (
          <div className="campo">
            <label htmlFor={`${id}-formato`}>Formato del file</label>
            <select id={`${id}-formato`} value={formato} onChange={(e) => { setFormato(e.target.value); setAnteprima(undefined); }}>
              <option value="">Modello standard</option>
              {formati.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </div>
        )}
        <div className="campo">
          <label htmlFor={`${id}-file`}>File Excel (.xlsx, al massimo 2 MB)</label>
          <input ref={inputFile} id={`${id}-file`} type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" onChange={nuovoFile} />
        </div>
        <div className="azioni">
          <button type="button" disabled={lavoro} onClick={() => void carica()}>{lavoro && !anteprima ? "Controllo in corso…" : "Carica e controlla"}</button>
        </div>
      </div>
      <Messaggio testo={errore} />
      <Messaggio testo={esito} tipo="ok" />
      {anteprima && (
        <div>
          <h4 ref={titoloAnteprima} tabIndex={-1}>Anteprima dal {anteprima.coverage_start} al {anteprima.coverage_end}</h4>
          {conErrori ? (
            <>
              <Messaggio testo={`Errore: ${anteprima.error_count} righe su ${anteprima.row_count} hanno errori. Correggi il file e caricalo di nuovo: finché ci sono errori non si può confermare.`} />
              <table>
                <caption>Righe con errori</caption>
                <thead><tr><th scope="col">Riga del file</th><th scope="col">Colonna</th><th scope="col">Problema</th></tr></thead>
                <tbody>
                  {anteprima.errors.map((er, i) => (
                    <tr key={`${er.row}-${er.code}-${i}`}><td>{er.row}</td><td>{er.column ?? "—"}</td><td>{ERRORI_RIGA[er.code] ?? "valore non valido"}</td></tr>
                  ))}
                </tbody>
              </table>
              {anteprima.errors_truncated && <p>Sono mostrati solo i primi errori: correggi questi e ricarica.</p>}
            </>
          ) : (
            <>
              <p role="status">
                {anteprima.row_count} righe lette. Nuovi turni: {anteprima.new_count}; cambiati: {anteprima.replaced_count}; tolti: {anteprima.removed_count}; invariati: {anteprima.unchanged_count}.
              </p>
              {anteprima.stale && <Messaggio testo="Attenzione: i turni della sede sono cambiati dopo l'anteprima. Carica di nuovo il file prima di confermare." />}
              {anteprima.changes.length > 0 && (
                <table>
                  <caption>Cosa cambia</caption>
                  <thead><tr><th scope="col">Operatore</th><th scope="col">Giorno</th><th scope="col">Variazione</th><th scope="col">Ore prima</th><th scope="col">Ore dopo</th></tr></thead>
                  <tbody>
                    {anteprima.changes.map((c) => (
                      <tr key={`${c.operator_id}-${c.service_date}`}>
                        <td>{nomi.get(c.operator_id) ?? "Operatore non più in elenco"}</td>
                        <td>{c.service_date}</td>
                        <td>{AZIONE[c.action]}</td>
                        <td>{ore(c.work_minutes_before)}</td>
                        <td>{ore(c.work_minutes_after)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {servePermesso && (
                <div className="campo">
                  <input id={`${id}-accetto`} type="checkbox" checked={accetto} onChange={(e) => setAccetto(e.target.checked)} />
                  <label htmlFor={`${id}-accetto`}>Ho letto: {tolti.length} turni verranno tolti perché gli operatori non compaiono nel file</label>
                </div>
              )}
              <div className="azioni">
                <button type="button" disabled={lavoro || anteprima.stale || (servePermesso && !accetto)} onClick={() => void conferma()}>
                  {lavoro ? "Conferma in corso…" : "Conferma importazione"}
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </section>
  );
}
