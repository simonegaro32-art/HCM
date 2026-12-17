// Calendario settimanale dei turni della sede (UI-RES-04): una riga per operatore attivo, per ogni giorno gli intervalli
// di lavoro e le pause; un giorno senza turno resta vuoto (nessun turno standard inventato). Settimana sempre visibile;
// nessun dato della settimana precedente resta a schermo durante il caricamento.
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import type { Operatore } from "../operatori/api";
import { lunedi, nomeGiorno, oggiSede, piuGiorni } from "../veicoli/calendario";
import { elencoTurni, operatoriSede, type Turno } from "./api";
import type { ContestoTurni } from "./contesto";
import Editor from "./Editor";
import { TESTO_RETE } from "./testi";

type Caricamento = "carico" | "ok" | "errore";
/** Riga del calendario: un operatore attivo dell'elenco o, per non nascondere dati, chi ha turni ma non è più in elenco
 * (trasferito qui solo in un giorno futuro, diventato non attivo, oltre il limite dell'elenco). */
interface Riga { id: string; nome: string }
interface Selezionato { riga: Riga; giorno: string; turno: Turno | undefined }

export function testoTurno(t: Turno | undefined): string {
  if (!t) return "—";
  if (t.segments.length === 0) return "Nessun turno";
  return t.segments.map((s) => (s.kind === "pausa" ? `pausa ${s.local_start}–${s.local_end}` : `${s.local_start}–${s.local_end}`)).join(", ");
}

/** `aggiorna`: cambia quando i turni sono cambiati altrove (import confermato) e il calendario va ricaricato. */
export default function Calendario({ ctx, aggiorna = 0 }: { ctx: ContestoTurni; aggiorna?: number }) {
  const { client, tenantId, siteId, fuso } = ctx;
  const id = useId();
  const oggi = oggiSede(Date.now(), fuso);
  const [primo, setPrimo] = useState(() => lunedi(oggi));
  const [operatori, setOperatori] = useState<Operatore[]>([]);
  const [troncato, setTroncato] = useState(false);
  const [salvataggio, setSalvataggio] = useState(false);
  const titolo = useRef<HTMLHeadingElement>(null);
  const [turni, setTurni] = useState<Turno[]>([]);
  const [caricamento, setCaricamento] = useState<Caricamento>("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [esito, setEsito] = useState<string | undefined>();
  const [scelto, setScelto] = useState<Selezionato | undefined>();
  const [giro, setGiro] = useState(0);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;
  const giorni = useMemo(() => Array.from({ length: 7 }, (_, i) => piuGiorni(primo, i)), [primo]);

  useEffect(() => {
    const c = new AbortController();
    setCaricamento("carico");
    setErrore(undefined);
    setOperatori([]);
    setTurni([]);
    void (async () => {
      const [o, t] = await Promise.all([
        operatoriSede(client, tenantId, siteId, c.signal),
        elencoTurni(client, tenantId, siteId, giorni[0]!, giorni[6]!, c.signal),
      ]);
      if (c.signal.aborted) return;
      if (o.tipo === "ok" && t.tipo === "ok") {
        setOperatori(o.dati.items);
        setTroncato(o.dati.troncato);
        setTurni(t.dati.items);
        setCaricamento("ok");
        return;
      }
      const e = t.tipo !== "ok" ? t : o.tipo !== "ok" ? o : undefined;
      if (!e) return;
      if (e.tipo === "problema" && e.problema.stato === 403 && t.tipo !== "ok") ctxRef.current.suNegato();
      setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento del calendario") : ctxRef.current.fallimento(e, "Il caricamento del calendario"));
      setCaricamento("errore");
    })().catch(() => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, giorni, giro, aggiorna]);

  const turno = useCallback((op: string, g: string) => turni.find((t) => t.operator_id === op && t.service_date === g), [turni]);
  const titoloSettimana = `${nomeGiorno(giorni[0]!)} – ${nomeGiorno(giorni[6]!)}`;
  const nome = (o: Operatore) => `${o.first_name} ${o.last_name} (${o.code})`;
  const righe = useMemo<Riga[]>(() => {
    const note = operatori.map((o) => ({ id: o.id, nome: nome(o) }));
    const altri = [...new Set(turni.map((t) => t.operator_id))].filter((op) => !operatori.some((o) => o.id === op));
    return [...note, ...altri.map((op, i) => ({ id: op, nome: `Operatore non più in elenco ${i + 1}` }))];
  }, [operatori, turni]);
  const chiudi = () => { setScelto(undefined); titolo.current?.focus(); };
  const settimanaDa = (p: (x: string) => string) => { setScelto(undefined); setEsito(undefined); setPrimo(p); };

  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`} ref={titolo} tabIndex={-1}>Calendario dei turni</h3>
      <div className="filtri" role="group" aria-label="Settimana">
        <span>Settimana: {titoloSettimana}</span>
        <div className="azioni">
          <button type="button" disabled={salvataggio} onClick={() => settimanaDa((p) => piuGiorni(p, -7))}>Settimana precedente</button>
          <button type="button" disabled={salvataggio} onClick={() => settimanaDa(() => lunedi(oggi))}>Questa settimana</button>
          <button type="button" disabled={salvataggio} onClick={() => settimanaDa((p) => piuGiorni(p, 7))}>Settimana successiva</button>
          <button type="button" disabled={salvataggio} onClick={() => { setScelto(undefined); setEsito(undefined); setGiro((n) => n + 1); }}>Ricarica</button>
        </div>
      </div>
      <Messaggio testo={errore} />
      <Messaggio testo={esito} tipo="ok" />
      {caricamento === "carico" && <p role="status">Caricamento dei turni…</p>}
      {caricamento === "ok" && troncato && (
        <Messaggio testo="Attenzione: la sede ha più di 500 operatori attivi e il calendario ne mostra solo una parte." />
      )}
      {caricamento === "ok" && righe.length === 0 && (
        <p role="status">In questa sede non c'è ancora nessun operatore attivo. Aggiungili dalla pagina «Operatori».</p>
      )}
      {caricamento === "ok" && righe.length > 0 && (
        <table>
          <caption>Turni della settimana {titoloSettimana}. Orari nel fuso della sede; «—» = nessun turno inserito.</caption>
          <thead><tr>
            <th scope="col">Operatore</th>
            {giorni.map((g) => <th scope="col" key={g}>{nomeGiorno(g)}</th>)}
          </tr></thead>
          <tbody>
            {righe.map((o) => (
              <tr key={o.id}>
                <th scope="row">{o.nome}</th>
                {giorni.map((g) => {
                  const t = turno(o.id, g);
                  const fuori = !operatori.some((x) => x.id === o.id);
                  return (
                    <td key={g}>
                      {testoTurno(t)}
                      {g >= oggi && (!fuori || (t && t.segments.length > 0)) && (
                        <>
                          <br />
                          <button
                            type="button"
                            aria-label={`${t ? "Modifica" : "Inserisci"} turno di ${o.nome} del ${nomeGiorno(g)}`}
                            onClick={() => { setEsito(undefined); setScelto({ riga: o, giorno: g, turno: t }); }}
                          >
                            {t ? "Modifica" : "Inserisci"}
                          </button>
                        </>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {scelto && (
        <Editor
          key={`${scelto.riga.id}-${scelto.giorno}-${scelto.turno?.id ?? "nuovo"}`}
          ctx={ctx}
          operatore={scelto.riga.id}
          nome={scelto.riga.nome}
          giorno={scelto.giorno}
          etichettaGiorno={nomeGiorno(scelto.giorno)}
          turno={scelto.turno}
          suInvio={setSalvataggio}
          suAnnulla={chiudi}
          suFatto={(t) => {
            chiudi();
            setEsito(`Fatto: turno di ${scelto.riga.nome} del ${nomeGiorno(scelto.giorno)} salvato (revisione ${t.revision_no}).`);
            setGiro((n) => n + 1);
          }}
        />
      )}
    </section>
  );
}
