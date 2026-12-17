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
interface Selezionato { operatore: Operatore; giorno: string; turno: Turno | undefined }

export function testoTurno(t: Turno | undefined): string {
  if (!t) return "—";
  if (t.segments.length === 0) return "Nessun turno";
  return t.segments.map((s) => (s.kind === "pausa" ? `pausa ${s.local_start}–${s.local_end}` : `${s.local_start}–${s.local_end}`)).join(", ");
}

export default function Calendario({ ctx }: { ctx: ContestoTurni }) {
  const { client, tenantId, siteId, fuso } = ctx;
  const id = useId();
  const oggi = oggiSede(Date.now(), fuso);
  const [primo, setPrimo] = useState(() => lunedi(oggi));
  const [operatori, setOperatori] = useState<Operatore[]>([]);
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
        setOperatori(o.dati);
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
  }, [client, tenantId, siteId, giorni, giro]);

  const turno = useCallback((op: string, g: string) => turni.find((t) => t.operator_id === op && t.service_date === g), [turni]);
  const titoloSettimana = `${nomeGiorno(giorni[0]!)} – ${nomeGiorno(giorni[6]!)}`;
  const nome = (o: Operatore) => `${o.first_name} ${o.last_name} (${o.code})`;

  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`}>Calendario dei turni</h3>
      <div className="filtri" role="group" aria-label="Settimana">
        <span>Settimana: {titoloSettimana}</span>
        <div className="azioni">
          <button type="button" onClick={() => { setScelto(undefined); setPrimo((p) => piuGiorni(p, -7)); }}>Settimana precedente</button>
          <button type="button" onClick={() => { setScelto(undefined); setPrimo(lunedi(oggi)); }}>Questa settimana</button>
          <button type="button" onClick={() => { setScelto(undefined); setPrimo((p) => piuGiorni(p, 7)); }}>Settimana successiva</button>
        </div>
      </div>
      <Messaggio testo={errore} />
      <Messaggio testo={esito} tipo="ok" />
      {caricamento === "carico" && <p role="status">Caricamento dei turni…</p>}
      {caricamento === "ok" && operatori.length === 0 && (
        <p role="status">In questa sede non c'è ancora nessun operatore attivo. Aggiungili dalla pagina «Operatori».</p>
      )}
      {caricamento === "ok" && operatori.length > 0 && (
        <table>
          <caption>Turni della settimana {titoloSettimana}. Orari nel fuso della sede; «—» = nessun turno inserito.</caption>
          <thead><tr>
            <th scope="col">Operatore</th>
            {giorni.map((g) => <th scope="col" key={g}>{nomeGiorno(g)}</th>)}
          </tr></thead>
          <tbody>
            {operatori.map((o) => (
              <tr key={o.id}>
                <th scope="row">{nome(o)}</th>
                {giorni.map((g) => {
                  const t = turno(o.id, g);
                  return (
                    <td key={g}>
                      {testoTurno(t)}
                      {g >= oggi && (
                        <>
                          <br />
                          <button
                            type="button"
                            aria-label={`${t ? "Modifica" : "Inserisci"} turno di ${nome(o)} del ${nomeGiorno(g)}`}
                            onClick={() => { setEsito(undefined); setScelto({ operatore: o, giorno: g, turno: t }); }}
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
          key={`${scelto.operatore.id}-${scelto.giorno}-${scelto.turno?.id ?? "nuovo"}`}
          ctx={ctx}
          operatore={scelto.operatore.id}
          nome={nome(scelto.operatore)}
          giorno={scelto.giorno}
          turno={scelto.turno}
          suAnnulla={() => setScelto(undefined)}
          suFatto={(t) => {
            setScelto(undefined);
            setEsito(`Fatto: turno di ${nome(scelto.operatore)} del ${scelto.giorno} salvato (revisione ${t.revision_no}).`);
            setGiro((n) => n + 1);
          }}
        />
      )}
    </section>
  );
}
