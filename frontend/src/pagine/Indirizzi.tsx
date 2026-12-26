// Indirizzi da controllare (W-OPS-012; DEC-167). Chi la usa: l'Amministrativo. Un operatore sul posto propone, l'ufficio decide:
// finché non lo fa l'anagrafica resta com'è. Azione primaria: correggere l'indirizzo del paziente. Le visite già concordate non
// cambiano da sole: dopo la correzione si dice quali controllare.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { Client } from "../api/client";
import { Messaggio, Selezione } from "../componenti/moduli";
import { useHub, type ContestoHub } from "../hub/contesto";
import { approvaProposta, elencoProposte, rifiutaProposta, testoErroreProposte, type Approva, type Proposta, type Proposte } from "../indirizzi/api";
import { CampoP } from "../pazienti/Domicilio";
import { geocodifica, type Candidato } from "../pazienti/api";
import { AVVISO_PROVA, testoQualita } from "../pazienti/testi";
import { quandoSede } from "../trasferimenti/ora";

const STATI: { valore: Proposta["state"]; testo: string }[] = [
  { valore: "in_attesa", testo: "Da controllare" }, { valore: "approvata", testo: "Corretti" }, { valore: "rifiutata", testo: "Non accettati" }, { valore: "sostituita", testo: "Sostituiti da una correzione più nuova" },
];
const riga = (i: Proposta["proposed"]) => `${i.street} ${i.civic}, ${i.postal_code ? `${i.postal_code} ` : ""}${i.city}`;
const punto = (i: Proposta["proposed"]) => (i.coordinates ? `est ${i.coordinates.east}, nord ${i.coordinates.north}` : "non indicato");
const num = (t: string) => (/^-?\d+([.,]\d+)?$/.test(t.trim()) ? Number(t.trim().replace(",", ".")) : Number.NaN);

export default function Indirizzi({ client, suNegato, suApriVisita }: { client: Client; suNegato(): void; suApriVisita(id: string): void }) {
  const ctx = useHub(client);
  const uid = useId();
  const [stato, setStato] = useState<Proposta["state"]>("in_attesa");
  const [dati, setDati] = useState<Proposte | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [esito, setEsito] = useState<{ testo: string; dopo?: Proposta } | undefined>();
  const [erroreAzione, setErroreAzione] = useState<string | undefined>(); // la rilettura non lo toglie
  const [negato, setNegato] = useState(false);
  const [giro, setGiro] = useState(0);
  const h = useRef<HTMLHeadingElement>(null);
  const suNegatoRef = useRef(suNegato);
  suNegatoRef.current = suNegato;

  useEffect(() => {
    const c = new AbortController();
    elencoProposte(ctx, stato, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") { setDati(e.dati); setErrore(undefined); return; }
      if (e.tipo === "problema" && e.problema.stato === 403) { setDati(null); setNegato(true); suNegatoRef.current(); return; }
      setErrore(ctx.fallimento(e, "La lettura degli indirizzi", testoErroreProposte));
    }, () => undefined);
    return () => c.abort();
  }, [ctx, stato, giro]);

  if (negato) {
    return (
      <section aria-labelledby={`${uid}-t`}>
        <h2 id={`${uid}-t`}>Indirizzi da controllare</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di controllare gli indirizzi. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const rileggi = () => setGiro((n) => n + 1);
  const superata = (testo: string) => { setEsito(undefined); setErroreAzione(testo); rileggi(); h.current?.focus(); };
  const deciso = (testo: string, dopo?: Proposta) => { setErroreAzione(undefined); setEsito({ testo, ...(dopo ? { dopo } : {}) }); rileggi(); h.current?.focus(); };
  const future = esito?.dopo?.future_visits ?? [];
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`} tabIndex={-1} ref={h}>Indirizzi da controllare</h2>
      <p>Correzioni mandate dagli operatori che erano sul posto. L'indirizzo del paziente cambia solo quando lo decidi tu.</p>
      <Selezione id={`${uid}-s`} etichetta="Mostra" valore={stato} opzioni={STATI} suCambio={(v) => { setDati(null); setEsito(undefined); setErroreAzione(undefined); setStato(STATI.find((x) => x.valore === v)?.valore ?? "in_attesa"); }} />
      <div className="azioni"><button type="button" onClick={() => { setEsito(undefined); setErroreAzione(undefined); rileggi(); }}>Aggiorna l'elenco</button></div>
      <Messaggio testo={esito?.testo} tipo="ok" />
      {future.length > 0 && (
        <div className="messaggio attenzione">
          <p><strong>Attenzione:</strong> {future.length === 1 ? "questa visita già concordata usa ancora l'indirizzo di prima" : `queste ${future.length} visite già concordate usano ancora l'indirizzo di prima`}. Aprile per controllare il giro.</p>
          <DaRivedere visite={future} fuso={ctx.fuso} suApriVisita={suApriVisita} />
        </div>
      )}
      <Messaggio testo={erroreAzione} />
      <Messaggio testo={errore} />
      {!dati && !errore && <p role="status">Caricamento degli indirizzi…</p>}
      {dati && <p>Da controllare: <strong>{dati.open_count}</strong>. Aggiornato il {quandoSede(dati.as_of, ctx.fuso)}.</p>}
      {dati?.items.length === 0 && <p role="status">{stato === "in_attesa" ? "Nessun indirizzo da controllare: per ora non c'è nulla da fare." : "Nessuna correzione in questo elenco."}</p>}
      {dati?.items.map((p) => <Voce key={`${p.id}-${p.patient_version}`} ctx={ctx} p={p} suDeciso={deciso} suSuperata={superata} suApriVisita={suApriVisita} />)}
    </section>
  );
}

function DaRivedere({ visite, fuso, suApriVisita }: { visite: Proposta["future_visits"]; fuso: string; suApriVisita(id: string): void }) {
  return <ul>{visite.map((v) => <li key={v.visit_id}><button type="button" onClick={() => suApriVisita(v.visit_id)}>Apri la visita del {quandoSede(v.starts_at, fuso)}</button></li>)}</ul>;
}

function Voce({ ctx, p, suDeciso, suSuperata, suApriVisita }: { ctx: ContestoHub; p: Proposta; suDeciso(testo: string, dopo?: Proposta): void; /** La proposta o il paziente sono cambiati: si rilegge e il motivo resta scritto in alto. */ suSuperata(testo: string): void; suApriVisita(id: string): void }) {
  const uid = useId();
  const [passo, setPasso] = useState<"approva" | "rifiuta" | undefined>();
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [erroreCampo, setErroreCampo] = useState<{ east?: string; north?: string }>({});
  const [est, setEst] = useState(p.proposed.coordinates ? String(p.proposed.coordinates.east) : "");
  const [nord, setNord] = useState(p.proposed.coordinates ? String(p.proposed.coordinates.north) : "");
  const [qualita, setQualita] = useState<Approva["geocode_quality"]>("manuale");
  const [candidati, setCandidati] = useState<Candidato[] | undefined>();
  const viva = useRef(true);
  const h = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const chi = p.patient_name ?? "Paziente";
  const indietro = () => { setPasso(undefined); setErrore(undefined); setErroreCampo({}); setCandidati(undefined); setTimeout(() => h.current?.focus(), 0); };

  async function manda(chiama: () => ReturnType<typeof rifiutaProposta>, azione: string, fatto: string) {
    if (invio) return;
    setErrore(undefined);
    setInvio(true);
    const e = await chiama();
    // l'esito si dice in alto, anche se intanto la scheda non c'è più
    if (e.tipo === "ok") return suDeciso(fatto, passo === "approva" ? e.dati : undefined);
    const testo = ctx.fallimento(e, azione, testoErroreProposte);
    if (!viva.current) return suSuperata(testo);
    setInvio(false);
    if (e.tipo === "problema" && [404, 409, 412].includes(e.problema.stato)) return suSuperata(testo);
    setErrore(testo);
  }
  function approva(ev: FormEvent) {
    ev.preventDefault();
    const e = num(est);
    const n = num(nord);
    const err = { ...(e >= -180 && e <= 180 ? {} : { east: "Scrivi un numero da -180 a 180." }), ...(n >= -90 && n <= 90 ? {} : { north: "Scrivi un numero da -90 a 90." }) };
    setErroreCampo(err);
    if (Object.keys(err).length) return document.getElementById(`${uid}-${err.east ? "e" : "n"}`)?.focus();
    const c = p.proposed.coordinates;
    // se il punto è quello proposto, decide il server da dove viene
    const corpo: Approva = c && c.east === e && c.north === n ? {} : { coordinates: { east: e, north: n }, geocode_quality: qualita ?? "manuale" };
    void manda(() => approvaProposta(ctx, p.id, p.patient_version ?? 0, corpo), "La correzione dell'indirizzo", `Fatto: l'indirizzo di ${chi} è corretto.`);
  }
  async function cerca() {
    setErrore(undefined);
    setInvio(true);
    const i = p.proposed;
    const e = await geocodifica(ctx.client, ctx.tenantId, ctx.siteId, { street: i.street, civic: i.civic, city: i.city, ...(i.postal_code ? { postal_code: i.postal_code } : {}) });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setErrore(ctx.fallimento(e, "La ricerca delle coordinate", testoErroreProposte));
    setCandidati(e.dati.candidates);
  }
  return (
    <article className="pannello" aria-labelledby={`${uid}-h`}>
      <h3 id={`${uid}-h`} tabIndex={-1} ref={h}>{chi}</h3>
      <p>Proposta da {p.operator_name} il {quandoSede(p.proposed_at, ctx.fuso)}, per la visita del {quandoSede(p.agreed_start, ctx.fuso)}.{Date.parse(p.received_at) - Date.parse(p.proposed_at) > 120_000 ? ` Arrivata il ${quandoSede(p.received_at, ctx.fuso)}, quando è tornata la rete.` : ""}</p>
      <table>
        <caption>Indirizzo di adesso e indirizzo proposto per {chi}.</caption>
        <thead><tr><th scope="col">Dato</th><th scope="col">Adesso</th><th scope="col">Proposto</th></tr></thead>
        <tbody>
          <tr><th scope="row">Indirizzo</th><td>{p.current ? riga(p.current) : "Nessun indirizzo"}</td><td>{p.address_changed ? <strong>{riga(p.proposed)}</strong> : "Uguale"}</td></tr>
          <tr><th scope="row">Punto sulla mappa</th><td>{p.current ? punto(p.current) : "non indicato"}</td><td>{p.coordinates_origin === null && !p.proposed.coordinates ? "Non indicato: va aggiunto prima di correggere" : `${punto(p.proposed)}${p.coordinates_origin === "segno" ? " (scritto dall'operatore)" : p.coordinates_origin === "telefono" ? " (dal telefono)" : " (quello di prima)"}`}</td></tr>
        </tbody>
      </table>
      {p.distance_m !== null && p.distance_m > 0 && <p>Il punto proposto è a {p.distance_m >= 1000 ? `${(p.distance_m / 1000).toLocaleString("it-IT", { maximumFractionDigits: 1 })} km` : `${p.distance_m} m`} da quello di adesso, in linea d'aria.</p>}
      {p.visit_address !== null && <p className="messaggio attenzione"><strong>Attenzione:</strong> la visita era in {p.visit_address}, che non è l'indirizzo di adesso. Il punto può riguardare quello: controlla prima di correggere.</p>}
      {p.note && <p className="testo-libero">Nota: {p.note}</p>}
      <Messaggio testo={errore} />
      {p.state === "approvata" && p.future_visits.length > 0 && (
        <>
          <p>Visite già concordate con un indirizzo diverso da quello di adesso, da controllare:</p>
          <DaRivedere visite={p.future_visits} fuso={ctx.fuso} suApriVisita={suApriVisita} />
        </>
      )}
      {p.state === "in_attesa" && !passo && (
        <div className="azioni">
          <button type="button" className="primaria" aria-describedby={`${uid}-h`} onClick={() => setPasso("approva")}>Controlla e correggi l'indirizzo</button>
          <button type="button" aria-describedby={`${uid}-h`} onClick={() => setPasso("rifiuta")}>Non accettare</button>
          <button type="button" aria-describedby={`${uid}-h`} onClick={() => suApriVisita(p.visit_id)}>Apri la visita</button>
        </div>
      )}
      {passo === "approva" && (
        <form className="modulo" noValidate aria-label={`Correggere l'indirizzo di ${chi}`} onSubmit={approva}>
          <p>L'indirizzo di {chi} diventa <strong>{riga(p.proposed)}</strong>. Citofono, referente e note d'accesso restano com'erano.</p>
          {p.future_visits.length > 0 && <p><strong>Attenzione:</strong> {p.future_visits.length === 1 ? "una visita già concordata non cambia da sola" : `${p.future_visits.length} visite già concordate non cambiano da sole`}. Dopo la correzione trovi qui l'elenco da controllare.</p>}
          <fieldset disabled={invio}>
            <legend>Punto sulla mappa</legend>
            <CampoP id={`${uid}-e`} etichetta="Coordinata est" obbligatorio numerico valore={est} errore={erroreCampo.east} suCambio={(v) => { setEst(v); setQualita("manuale"); }} />
            <CampoP id={`${uid}-n`} etichetta="Coordinata nord" obbligatorio numerico valore={nord} errore={erroreCampo.north} suCambio={(v) => { setNord(v); setQualita("manuale"); }} />
            <div className="azioni"><button type="button" onClick={() => void cerca()}>Cerca le coordinate (prova)</button></div>
            {candidati?.length === 0 && <p role="status">Nessun punto trovato: scrivi le coordinate a mano.</p>}
            {candidati && candidati.length > 0 && (
              <div role="group" aria-label="Punti trovati, di prova">
                <p><strong>Attenzione:</strong> {AVVISO_PROVA}</p>
                <ul>{candidati.map((c, i) => (
                  <li key={i}>{c.street} {c.civic}, {c.city}: est {c.coordinates.east}, nord {c.coordinates.north}, {testoQualita(c.geocode_quality)}{" "}
                    <button type="button" onClick={() => { setEst(String(c.coordinates.east)); setNord(String(c.coordinates.north)); setQualita(c.geocode_quality); setCandidati(undefined); }}>Usa il punto {i + 1}</button></li>
                ))}</ul>
              </div>
            )}
          </fieldset>
          <div className="azioni">
            <button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : "Conferma la correzione"}</button>
            <button type="button" disabled={invio} onClick={indietro}>Torna indietro</button>
          </div>
        </form>
      )}
      {passo === "rifiuta" && (
        <div role="group" aria-label={`Non accettare la correzione per ${chi}`}>
          <p>L'indirizzo resta com'è adesso. {p.operator_name} lo legge nell'app.</p>
          <div className="azioni">
            <button type="button" className="primaria" disabled={invio} onClick={() => void manda(() => rifiutaProposta(ctx, p.id), "La risposta alla proposta", "Fatto: correzione non accettata. L'indirizzo resta com'era.")}>{invio ? "Salvataggio in corso…" : "Conferma: non accettare"}</button>
            <button type="button" disabled={invio} onClick={indietro}>Torna indietro</button>
          </div>
        </div>
      )}
    </article>
  );
}
