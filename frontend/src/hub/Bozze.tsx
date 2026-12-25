// Le bozze personali della sede (W-HUB-010, UI-PLN-07): si riprendono o si scartano. Le vede solo chi le ha scritte.
import { useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { quandoSede } from "../trasferimenti/ora";
import { elencoBozze, eliminaBozza, type Bozza } from "./api";
import { useHub, type Vai } from "./contesto";

const nome = (b: Bozza, fuso: string) => `${b.kind === "nuova_richiesta" ? "Nuova richiesta" : `Modifica della visita${b.agreed_start ? ` del ${quandoSede(b.agreed_start, fuso)}` : ""}`}`;

export default function Bozze({ client, vai }: { client: Client; vai: Vai }) {
  const ctx = useHub(client);
  const { fuso, fallimento } = ctx;
  const uid = useId();
  const [righe, setRighe] = useState<Bozza[] | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [daScartare, setDaScartare] = useState<Bozza | null>(null);
  const [invio, setInvio] = useState(false);
  const [giro, setGiro] = useState(0);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const si = useRef<HTMLButtonElement>(null);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  useEffect(() => { if (daScartare) si.current?.focus(); }, [daScartare]);
  useEffect(() => {
    const c = new AbortController();
    void elencoBozze(ctxRef.current, undefined, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") { setRighe(e.dati.items); setErrore(undefined); } else setErrore(ctxRef.current.fallimento(e, "La lettura delle bozze"));
    }, () => undefined);
    return () => c.abort();
  }, [giro]);

  async function scarta(b: Bozza) {
    if (invio) return;
    setInvio(true);
    setErrore(undefined);
    const e = await eliminaBozza(ctx, b.id);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok" && !(e.tipo === "problema" && e.problema.stato === 404)) return setErrore(fallimento(e, "L'eliminazione della bozza"));
    setDaScartare(null);
    setRighe((x) => x && x.filter((y) => y.id !== b.id));
    setFatto("Fatto: bozza scartata. Nessuna visita e nessuna richiesta è cambiata.");
    titolo.current?.focus();
  }
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Bozze</h2>
      <p>Il lavoro che hai lasciato a metà in questa sede. Le vedi solo tu e non riservano nulla: orari, operatori e veicoli restano liberi per gli altri finché non confermi.</p>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errore} />
      {!righe && !errore && <p role="status">Caricamento delle bozze…</p>}
      {!righe && errore && <button type="button" onClick={() => { setErrore(undefined); setGiro((n) => n + 1); }}>Riprova</button>}
      {righe?.length === 0 && <p>Nessuna bozza. Si salvano da sole mentre scrivi una nuova richiesta o modifichi una visita.</p>}
      {righe && righe.length > 0 && (
        <table>
          <caption>Bozze salvate, dalla più recente.</caption>
          <thead><tr><th scope="col">Che cosa</th><th scope="col">Paziente</th><th scope="col">Salvata il</th><th scope="col">Da sapere</th><th scope="col">Azioni</th></tr></thead>
          <tbody>{righe.map((b) => (
            <tr key={b.id}>
              <th scope="row">{nome(b, fuso)}</th>
              <td>{b.patient_name ?? "Non ancora scelto o non visibile"}</td>
              <td>{quandoSede(b.updated_at, fuso)}</td>
              <td>{b.stale ? "Attenzione: la visita è cambiata dopo la bozza" : "Niente"}</td>
              <td><div className="azioni">
                <button type="button" aria-label={`Riprendi: ${nome(b, fuso)}, salvata il ${quandoSede(b.updated_at, fuso)}`} onClick={() => vai(b.kind === "nuova_richiesta" ? { t: "nuova", bozza: b.id } : { t: "visita", id: b.visit_id!, bozza: b.id })}>Riprendi</button>
                <button type="button" aria-label={`Scarta: ${nome(b, fuso)}, salvata il ${quandoSede(b.updated_at, fuso)}`} onClick={() => { setFatto(undefined); setDaScartare(b); }}>Scarta</button>
              </div></td>
            </tr>
          ))}</tbody>
        </table>
      )}
      {daScartare && (
        <div className="conferma" role="group" aria-label="Conferma dello scarto">
          <p>Scartare la bozza «{nome(daScartare, fuso)}», salvata il {quandoSede(daScartare.updated_at, fuso)}? Non si può recuperare.</p>
          <div className="azioni">
            <button type="button" ref={si} className="pericolo" disabled={invio} onClick={() => void scarta(daScartare)}>{invio ? "Eliminazione…" : "Scarta la bozza"}</button>
            <button type="button" disabled={invio} onClick={() => { setDaScartare(null); titolo.current?.focus(); }}>Tienila</button>
          </div>
        </div>
      )}
    </section>
  );
}
