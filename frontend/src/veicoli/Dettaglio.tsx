// Dettaglio di un veicolo (UI-RES-06/07): targa (facoltativa, DEC-74) e stato con If-Match; fermi in corso e programmati
// con motivo e orari nel fuso della sede; registrazione immediata di un fermo (il fatto reale non aspetta: nessuna
// conferma delle visite qui); poi le visite colpite e gli scenari per riorganizzarle (W-VEH-005, UI-RES-07); fine anticipata e annullamento; storico.
// Rientro in sede (W-VEH-007, DEC-75): lo registra una persona, mai dedotto da un orario stimato; la preparazione
// facoltativa (vuota = parametro della sede) diventa un fermo «Preparazione» fino alla sua fine.
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { visiteColpite } from "../scenari/api";
import Colpite from "../scenari/Colpite";
import { daOraLocale, quandoSede } from "../trasferimenti/ora";
import { leggiRientri, leggiVeicolo, modificaVeicolo, registraFermo, registraRientro, terminaFermo, type EventoVeicolo, type Indisponibilita, type Motivo, type Rientro, type VeicoloDettaglio } from "./api";
import type { Esito } from "../operatori/api";
import type { ContestoVeicoli } from "./contesto";
import { AIUTO_TARGA, MOTIVI, STATO_FERMO, testoMotivo, testoStato, TESTO_RETE } from "./testi";

const AZIONI: Record<EventoVeicolo["action"], string> = {
  creato: "Veicolo creato",
  targa_modificata: "Targa modificata",
  stato_cambiato: "Stato cambiato",
  indisponibilita_registrata: "Fermo registrato",
  indisponibilita_terminata: "Fermo chiuso o accorciato",
  indisponibilita_annullata: "Fermo annullato",
  rientro_registrato: "Rientro in sede registrato",
};

const MINUTI = /^(\d|[1-5]\d|60)$/;

export default function Dettaglio({ ctx, id, suTorna, suCambiato }: { ctx: ContestoVeicoli; id: string; suTorna(): void; suCambiato(): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [v, setV] = useState<VeicoloDettaglio | null>(null);
  const [caricamento, setCaricamento] = useState<"carico" | "ok" | "errore">("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [targa, setTarga] = useState("");
  const [motivo, setMotivo] = useState<Motivo>("manutenzione");
  const [inizio, setInizio] = useState("");
  const [fine, setFine] = useState("");
  const [sulPosto, setSulPosto] = useState(false);
  const [rientroSquadra, setRientroSquadra] = useState("");
  /** Visite confermate che l'ultimo fermo ha reso non fattibili; `null` = non si e riusciti a leggerle. */
  const [colpite, setColpite] = useState<{ ids: string[] | null; n: number } | undefined>();
  const [nuoveFini, setNuoveFini] = useState<Record<string, string>>({});
  const [rientri, setRientri] = useState<Rientro[]>([]);
  const [rientriErrore, setRientriErrore] = useState<string | null>(null);
  const [rientratoAlle, setRientratoAlle] = useState("");
  const [preparazione, setPreparazione] = useState("");
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const caricato = v !== null;
  useEffect(() => { if (caricato) titolo.current?.focus(); }, [caricato]); // il focus va sul dettaglio appena aperto

  const ricarica = useCallback(async (segnale?: AbortSignal) => {
    const [e, r] = await Promise.all([leggiVeicolo(client, tenantId, siteId, id, segnale), leggiRientri(client, tenantId, siteId, id, segnale)]);
    if (!viva.current || segnale?.aborted) return;
    if (e.tipo === "ok") {
      setV(e.dati);
      if (r.tipo === "ok") {
        setRientri(r.dati.items);
        setRientriErrore(null);
      } else {
        setRientri([]);
        setRientriErrore(r.tipo === "rete" ? TESTO_RETE("La lettura dei rientri") : fallimento(r, "La lettura dei rientri"));
      }
      setTarga(e.dati.plate ?? "");
      setCaricamento("ok");
    } else {
      setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimento(e, "Il caricamento"));
      setCaricamento("errore");
    }
  }, [client, tenantId, siteId, id, fallimento]);

  useEffect(() => {
    const c = new AbortController();
    void ricarica(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [ricarica]);

  /** Esegue una scrittura: messaggio solo dopo la risposta del server; su 412/428/409 ricarica i dati. */
  async function scrivi<T>(azione: string, chiamata: () => Promise<Esito<T>>, riuscito: string | ((dati: T) => string)) {
    if (invio) return false;
    setInvio(true);
    setErrore(undefined);
    setFatto(undefined);
    const e = await chiamata();
    if (!viva.current) return false;
    setInvio(false);
    if (e.tipo !== "ok") {
      setErrore(e.tipo === "rete" ? TESTO_RETE(azione) : fallimento(e, azione));
      if (e.tipo === "problema" && [409, 412, 428].includes(e.problema.stato) && !["targa_esistente"].includes(e.problema.code)) await ricarica();
      return false;
    }
    setFatto(`Fatto: ${typeof riuscito === "string" ? riuscito : riuscito(e.dati)}.`);
    suCambiato();
    await ricarica();
    return true;
  }

  async function salvaTarga(ev: FormEvent, togli = false) {
    ev.preventDefault();
    if (!v) return;
    await scrivi("La modifica della targa", () => modificaVeicolo(client, tenantId, siteId, id, v.version, { plate: togli ? null : targa.trim() || null }), togli || !targa.trim() ? "targa tolta" : "targa salvata");
  }

  async function cambiaStato() {
    if (!v) return;
    const nuovo = v.status === "attivo" ? "non_attivo" : "attivo";
    await scrivi("Il cambio di stato", () => modificaVeicolo(client, tenantId, siteId, id, v.version, { status: nuovo }), nuovo === "attivo" ? "veicolo di nuovo attivo" : "veicolo segnato come non attivo");
  }

  async function registra(ev: FormEvent) {
    ev.preventDefault();
    const da = inizio ? daOraLocale(inizio, fuso) : undefined;
    const a = fine ? daOraLocale(fine, fuso) : undefined;
    if ((da && da.tipo === "errore") || (a && a.tipo === "errore")) return setErrore("Errore: l'ora scelta non esiste nel fuso della sede (cambio dell'ora legale). Scegli un'altra ora.");
    const daIso = da?.tipo === "ok" ? da : undefined;
    const aIso = a?.tipo === "ok" ? a : undefined;
    if (daIso && aIso && aIso.istante <= daIso.istante) return setErrore("Errore: la fine deve essere dopo l'inizio.");
    const fermoLi = motivo === "guasto" && sulPosto;
    const squadra = fermoLi && rientroSquadra ? daOraLocale(rientroSquadra, fuso) : undefined;
    if (squadra?.tipo === "errore") return setErrore("Errore: l'ora scelta non esiste nel fuso della sede (cambio dell'ora legale). Scegli un'altra ora.");
    setColpite(undefined);
    let creato: Indisponibilita | undefined;
    const ok = await scrivi(
      "La registrazione del fermo",
      () => registraFermo(client, tenantId, siteId, id, {
        reason_code: motivo, immobilized: fermoLi, ...(!fermoLi && daIso ? { starts_at: daIso.iso } : {}), ...(aIso ? { ends_at: aIso.iso } : {}), ...(squadra ? { crew_return_at: squadra.iso } : {}),
      }),
      (dati: Indisponibilita) => { creato = dati; return "fermo registrato"; },
    );
    if (!ok || !creato) return;
    setInizio(""); setFine(""); setSulPosto(false); setRientroSquadra("");
    const ids = await visiteColpite(client, tenantId, siteId, id, creato.created_at);
    if (viva.current) setColpite((x) => ({ ids, n: (x?.n ?? 0) + 1 }));
  }

  async function termina(f: Indisponibilita, conFine: boolean) {
    const valore = nuoveFini[f.id] ?? "";
    let iso: string | undefined;
    if (conFine) {
      const a = daOraLocale(valore, fuso);
      if (a.tipo === "errore") return setErrore(a.motivo === "mancante" ? "Errore: scrivi la nuova fine del fermo." : "Errore: l'ora scelta non esiste nel fuso della sede (cambio dell'ora legale). Scegli un'altra ora.");
      iso = a.iso;
    }
    const ok = await scrivi(
      f.state === "programmata" && !conFine ? "L'annullamento del fermo" : "La chiusura del fermo",
      () => terminaFermo(client, tenantId, siteId, id, f.id, iso),
      (dati: Indisponibilita) => (dati.state === "annullata" ? "fermo annullato" : conFine ? "fine del fermo anticipata" : "fermo chiuso adesso"),
    );
    if (ok) setNuoveFini((n) => ({ ...n, [f.id]: "" }));
  }

  async function rientra(ev: FormEvent) {
    ev.preventDefault();
    const quando = rientratoAlle ? daOraLocale(rientratoAlle, fuso) : undefined;
    if (quando && quando.tipo === "errore") return setErrore("Errore: l'ora scelta non esiste nel fuso della sede (cambio dell'ora legale). Scegli un'altra ora.");
    const minuti = preparazione.trim();
    if (minuti && !MINUTI.test(minuti)) return setErrore("Errore: la preparazione va da 0 a 60 minuti.");
    const ok = await scrivi(
      "La registrazione del rientro",
      () => registraRientro(client, tenantId, siteId, id, { ...(quando?.tipo === "ok" ? { returned_at: quando.iso } : {}), ...(minuti ? { preparation_minutes: Number(minuti) } : {}) }),
      (dati: Rientro) =>
        dati.preparation?.ends_at
          ? `rientro registrato; il veicolo è in preparazione fino a ${quandoSede(dati.preparation.ends_at, fuso)}`
          : "rientro registrato; il veicolo è subito utilizzabile",
    );
    if (ok) { setRientratoAlle(""); setPreparazione(""); }
  }

  if (caricamento === "carico") return <p role="status">Caricamento del veicolo…</p>;
  if (!v) {
    return (
      <section>
        <Messaggio testo={errore} />
        <button type="button" onClick={suTorna}>Torna all'elenco</button>
      </section>
    );
  }
  const fermi = v.unavailability;
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Veicolo {v.code}</h3>
      <button type="button" onClick={suTorna}>Torna all'elenco</button>
      <Messaggio testo={errore} />
      <Messaggio testo={fatto} tipo="ok" />
      <dl>
        <dt>Codice</dt><dd>{v.code} (non si può cambiare)</dd>
        <dt>Targa</dt><dd>{v.plate ?? "Nessuna"}</dd>
        <dt>Stato</dt><dd>{testoStato(v.status)}</dd>
        <dt>Adesso</dt><dd>{v.status !== "attivo" ? "Non utilizzabile: il veicolo non è attivo" : v.available_now ? "Disponibile" : "Fermo"}</dd>
      </dl>

      <form className="modulo" onSubmit={(ev) => void salvaTarga(ev)} aria-label="Modifica della targa">
        <div className="campo">
          <label htmlFor={`${uid}-targa`}>Targa</label>
          <input id={`${uid}-targa`} type="text" maxLength={20} autoComplete="off" value={targa} aria-describedby={`${uid}-targa-aiuto`} onChange={(ev) => setTarga(ev.target.value)} />
          <p id={`${uid}-targa-aiuto`} className="aiuto">{AIUTO_TARGA}</p>
        </div>
        <div className="azioni">
          <button type="submit" disabled={invio}>Salva targa</button>
          {v.plate && <button type="button" disabled={invio} onClick={(ev) => void salvaTarga(ev, true)}>Togli targa</button>}
        </div>
      </form>
      <div className="azioni sezione">
        <button type="button" disabled={invio} onClick={() => void cambiaStato()}>{v.status === "attivo" ? "Segna come non attivo" : "Segna come attivo"}</button>
      </div>
      <p className="aiuto">Un veicolo non attivo non è mai disponibile. Nulla si cancella: fermi e storico restano.</p>

      {colpite && <Colpite key={`${colpite.ids?.join() ?? ""}-${colpite.n}`} ctx={ctx} visite={colpite.ids} chi="questo veicolo" suConfermato={(testo) => { setColpite(undefined); setFatto(testo); void ricarica(); }} suRileggi={(testo) => { setColpite(undefined); void ricarica().then(() => { if (viva.current) setErrore(testo); }); }} />}
      <form className="modulo" onSubmit={(ev) => void registra(ev)} aria-labelledby={`${uid}-fermo`}>
        <h4 id={`${uid}-fermo`}>Registra un fermo</h4>
        <p>Il fermo vale subito: dal suo inizio il veicolo non si usa. Orari nel fuso della sede.</p>
        <Selezione id={`${uid}-motivo`} etichetta="Motivo" valore={motivo} suCambio={(x) => setMotivo(x as Motivo)} opzioni={MOTIVI.map((m) => ({ valore: m.valore, testo: m.testo }))} />
        {motivo === "guasto" && (
          <div className="campo">
            <input id={`${uid}-posto`} type="checkbox" checked={sulPosto} aria-describedby={`${uid}-posto-aiuto`} onChange={(ev) => setSulPosto(ev.target.checked)} />
            <label htmlFor={`${uid}-posto`}>Il veicolo è fermo sul posto e non torna in sede da solo</label>
            <p id={`${uid}-posto-aiuto`} className="aiuto">Vale da adesso. Le visite che restano nel giro diventano da riorganizzare.</p>
          </div>
        )}
        {motivo === "guasto" && sulPosto && (
          <div className="campo">
            <label htmlFor={`${uid}-squadra`}>Quando la squadra torna in sede</label>
            <input id={`${uid}-squadra`} type="datetime-local" value={rientroSquadra} aria-describedby={`${uid}-squadra-aiuto`} onChange={(ev) => setRientroSquadra(ev.target.value)} />
            <p id={`${uid}-squadra-aiuto`} className="aiuto">Obbligatorio se il veicolo era in giro. Fino a quell'ora la squadra non viene proposta per altre visite.</p>
          </div>
        )}
        {!(motivo === "guasto" && sulPosto) && <div className="campo">
          <label htmlFor={`${uid}-inizio`}>Inizio (facoltativo)</label>
          <input id={`${uid}-inizio`} type="datetime-local" value={inizio} aria-describedby={`${uid}-inizio-aiuto`} onChange={(ev) => setInizio(ev.target.value)} />
          <p id={`${uid}-inizio-aiuto`} className="aiuto">Se vuoto o già passato, il fermo parte da adesso.</p>
        </div>}
        <div className="campo">
          <label htmlFor={`${uid}-fine`}>Fine (facoltativa)</label>
          <input id={`${uid}-fine`} type="datetime-local" value={fine} aria-describedby={`${uid}-fine-aiuto`} onChange={(ev) => setFine(ev.target.value)} />
          <p id={`${uid}-fine-aiuto`} className="aiuto">Se vuota, il fermo resta aperto finché non lo chiudi (per esempio un guasto senza data di riparazione).</p>
        </div>
        <div className="azioni"><button type="submit" className="primaria" disabled={invio}>{invio ? "Invio in corso…" : "Registra fermo"}</button></div>
      </form>

      <form className="modulo" onSubmit={(ev) => void rientra(ev)} aria-labelledby={`${uid}-rientro`}>
        <h4 id={`${uid}-rientro`}>Registra il rientro in sede</h4>
        <p>Usalo quando il veicolo è davvero tornato in sede: il rientro non si deduce mai dall'orario previsto. Più avanti lo segnerà l'operatore dall'app.</p>
        <div className="campo">
          <label htmlFor={`${uid}-rientrato`}>Ora del rientro (facoltativa)</label>
          <input id={`${uid}-rientrato`} type="datetime-local" value={rientratoAlle} aria-describedby={`${uid}-rientrato-aiuto`} onChange={(ev) => setRientratoAlle(ev.target.value)} />
          <p id={`${uid}-rientrato-aiuto`} className="aiuto">Se vuota vale adesso. Al più 24 ore fa, mai nel futuro.</p>
        </div>
        <div className="campo">
          <label htmlFor={`${uid}-prep`}>Preparazione in minuti (facoltativa)</label>
          <input id={`${uid}-prep`} type="text" inputMode="numeric" maxLength={2} value={preparazione} aria-describedby={`${uid}-prep-aiuto`} onChange={(ev) => setPreparazione(ev.target.value)} />
          <p id={`${uid}-prep-aiuto`} className="aiuto">Da 0 a 60. Se vuota vale il valore della sede (pagina Parametri). Durante la preparazione il veicolo non si usa.</p>
        </div>
        <div className="azioni"><button type="submit" disabled={invio}>{invio ? "Invio in corso…" : "Registra rientro"}</button></div>
      </form>

      <h4>Fermi in corso e programmati</h4>
      {fermi.length === 0 ? (
        <p>Nessun fermo in corso o programmato.</p>
      ) : (
        <table>
          <caption>Fermi del veicolo {v.code}. Orari nel fuso della sede.</caption>
          <thead><tr><th scope="col">Motivo</th><th scope="col">Inizio</th><th scope="col">Fine</th><th scope="col">Stato</th><th scope="col">Azioni</th></tr></thead>
          <tbody>
            {fermi.map((f) => (
              <tr key={f.id}>
                <th scope="row">{testoMotivo(f.reason_code)}{f.source === "rientro" ? " (dopo il rientro)" : ""}{f.immobilized ? " (fermo sul posto)" : ""}</th>
                <td>{quandoSede(f.starts_at, fuso)}</td>
                <td>{f.ends_at ? quandoSede(f.ends_at, fuso) : "Non nota"}{f.ended_early ? " (anticipata)" : ""}</td>
                <td>{STATO_FERMO[f.state] ?? f.state}</td>
                <td>
                  <button type="button" disabled={invio} aria-describedby={`${uid}-f-${f.id}`} onClick={() => void termina(f, false)}>{f.state === "programmata" ? "Annulla fermo" : "Chiudi adesso"}</button>
                  <div className="campo">
                    <label htmlFor={`${uid}-nf-${f.id}`}>Nuova fine</label>
                    <input id={`${uid}-nf-${f.id}`} type="datetime-local" aria-describedby={`${uid}-f-${f.id}`} value={nuoveFini[f.id] ?? ""} onChange={(ev) => setNuoveFini((n) => ({ ...n, [f.id]: ev.target.value }))} />
                  </div>
                  <button type="button" disabled={invio} aria-describedby={`${uid}-f-${f.id}`} onClick={() => void termina(f, true)}>Anticipa la fine</button>
                  <span id={`${uid}-f-${f.id}`} hidden>Fermo per {testoMotivo(f.reason_code)} dal {quandoSede(f.starts_at, fuso)}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h4>Ultimi rientri</h4>
      {rientriErrore ? (
        <p role="alert">{rientriErrore}</p>
      ) : rientri.length === 0 ? (
        <p>Nessun rientro registrato.</p>
      ) : (
        <table>
          <caption>Rientri in sede del veicolo {v.code}, dal più recente. Orari nel fuso della sede.</caption>
          <thead><tr><th scope="col">Rientro</th><th scope="col">Registrato</th><th scope="col">Preparazione</th></tr></thead>
          <tbody>
            {rientri.map((r) => (
              <tr key={r.id}>
                <th scope="row">{quandoSede(r.returned_at, fuso)}</th>
                <td>{quandoSede(r.recorded_at, fuso)}</td>
                <td>{r.preparation_minutes === 0 ? "Nessuna" : `${r.preparation_minutes} minuti`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h4>Storico</h4>
      <ol>
        {v.events.slice().reverse().map((e, i) => (
          <li key={`${e.created_at}-${i}`}>
            {quandoSede(e.created_at, fuso)}: {AZIONI[e.action]}{e.status_after ? ` (${testoStato(e.status_after)})` : ""}
          </li>
        ))}
      </ol>
    </section>
  );
}
