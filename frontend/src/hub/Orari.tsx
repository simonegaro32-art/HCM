// Correggere gli orari veri di una visita completata (W-HUB-021, CA-HUB-021-01, DEC-157). Chi lo usa: l'Amministrativo, dopo avere
// sentito la squadra. Prima si vede che cosa cambia, poi si conferma con un motivo. L'orario concordato non cambia e gli orari
// registrati dagli operatori restano nella tabella della visita.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Nota, Selezione } from "../componenti/moduli";
import type { Problema } from "../operatori/api";
import { CampoR } from "../richieste/campi";
import { aOraLocale } from "../richieste/modello";
import { daOraLocale, quandoSede } from "../trasferimenti/ora";
import { anteprimaOrari, correggiOrari, type AnteprimaOrari, type MotivoRettifica, type Orari as Corpo, type VisitaDettaglio } from "./api";
import type { ContestoHub } from "./contesto";
import { NOTA_MASSIMA } from "./Note";
import { MOTIVI_RETTIFICA, testoErroreHub } from "./testi";

type Campo = "arrived_at" | "started_at" | "ended_at";
const CAMPI: { c: Campo; t: string }[] = [{ c: "arrived_at", t: "Arrivo" }, { c: "started_at", t: "Inizio" }, { c: "ended_at", t: "Fine" }];
const PER_CODICE: Record<string, string> = {
  orari_fuori_ordine: "l'arrivo viene prima dell'inizio, e l'inizio prima della fine.",
  orario_futuro: "la fine non può essere nel futuro.",
  orario_lontano_dal_giro: "un orario è troppo lontano dal giro di quella visita. Controlla la data.",
  orari_uguali: "gli orari sono uguali a quelli di adesso: non c'è niente da correggere.",
  nota_obbligatoria: "con «Altro motivo» serve una nota.",
};
const spiega = (p: Problema, azione: string) => {
  const t = p.campi.map((c) => PER_CODICE[c.codice]).find(Boolean) ?? PER_CODICE[p.code];
  return t ? `Errore: ${t}` : testoErroreHub(p, azione);
};
const minuti = (s: number) => `${Math.round(s / 60)} min`;
const puntualita = (m: number) => (m === 0 ? "all'ora concordata" : `${Math.abs(m)} min ${m > 0 ? "dopo" : "prima"}`);

export default function Orari({ ctx, visita: v, suFatto, suChiudi, suInvio }: {
  ctx: ContestoHub; visita: VisitaDettaglio; suFatto(testo: string): void; suChiudi(rileggi: boolean): void; suInvio(attivo: boolean): void;
}) {
  const { fuso, fallimento } = ctx;
  const uid = useId();
  /** Gli orari di adesso, con i secondi: un campo non toccato torna al server com'era. */
  const adesso = useRef({ arrived_at: v.execution?.arrived_at ?? "", started_at: v.execution?.started_at ?? "", ended_at: v.execution?.ended_at ?? "" }).current;
  const revisione = useRef(v.execution?.revision ?? 0).current;
  const scritti = useRef({ arrived_at: aOraLocale(adesso.arrived_at, fuso), started_at: aOraLocale(adesso.started_at, fuso), ended_at: aOraLocale(adesso.ended_at, fuso) }).current;
  const [campi, setCampi] = useState<Record<Campo, string>>(scritti);
  const [motivo, setMotivo] = useState<MotivoRettifica | "">("");
  const [nota, setNota] = useState("");
  const [errori, setErrori] = useState<Partial<Record<Campo | "motivo", string>>>({});
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [prova, setProva] = useState<{ corpo: Corpo; dati: AnteprimaOrari } | null>(null);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const titoloProva = useRef<HTMLHeadingElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current(false); }; }, []);
  useEffect(() => { if (prova) titoloProva.current?.focus(); }, [prova]);

  async function invia<T>(fai: () => Promise<T>): Promise<T | undefined> {
    setErrore(undefined);
    setInvio(true);
    suInvio(true);
    const e = await fai();
    suInvio(false);
    if (!viva.current) return undefined;
    setInvio(false);
    return e;
  }
  async function guarda(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    const err: typeof errori = {};
    const corpo: Corpo = { ...adesso, observed_revision: revisione };
    const istanti: number[] = [];
    for (const { c } of CAMPI) {
      if (campi[c] !== scritti[c]) {
        const o = daOraLocale(campi[c], fuso);
        if (o.tipo === "ok") corpo[c] = o.iso;
        else err[c] = "scrivi data e ora valide.";
      }
      istanti.push(Date.parse(corpo[c]));
    }
    // stesso minuto scritto: un campo cambiato va a :00, quello vicino ha ancora i suoi secondi veri. Si prende l'istante del vicino.
    const pari = (i: number, j: number) => {
      const [a, b] = [CAMPI[i]!.c, CAMPI[j]!.c];
      if (!(istanti[j]! < istanti[i]!) || campi[a] !== campi[b]) return;
      corpo[b] = corpo[a];
      istanti[j] = istanti[i]!;
    };
    if (!Object.keys(err).length) {
      pari(0, 1);
      pari(1, 2);
      if (istanti[1]! < istanti[0]!) err.started_at = "l'inizio non può essere prima dell'arrivo.";
      if (istanti[2]! < istanti[1]!) err.ended_at = "la fine non può essere prima dell'inizio.";
    }
    if (!motivo) err.motivo = "scegli il motivo.";
    setErrori(err);
    const primo = [...CAMPI.map((x) => x.c), "motivo" as const].find((c) => err[c]);
    if (primo) {
      document.getElementById(`${uid}-${primo}`)?.focus();
      return setErrore("Errore: controlla i campi segnati. Non è cambiato niente.");
    }
    if (motivo === "altro" && !nota.trim()) {
      document.getElementById(`${uid}-nota`)?.focus();
      return setErrore(`Errore: ${PER_CODICE["nota_obbligatoria"]}`);
    }
    const e = await invia(() => anteprimaOrari(ctx, v.id, corpo));
    if (!e) return;
    if (e.tipo !== "ok") return setErrore(fallimento(e, "Il controllo degli orari", spiega));
    setProva({ corpo, dati: e.dati });
  }
  async function conferma() {
    if (invio || !prova || !motivo) return;
    const e = await invia(() => correggiOrari(ctx, v.id, { ...prova.corpo, reason_code: motivo, note: nota.trim() || null }));
    if (!e) return;
    if (e.tipo !== "ok") return setErrore(fallimento(e, "La correzione degli orari", spiega));
    suFatto("Fatto: orari corretti. Quelli di prima restano nella visita.");
  }
  const torna = () => { setProva(null); setErrore(undefined); setTimeout(() => document.getElementById(`${uid}-arrived_at`)?.focus(), 0); };
  const cambia = (c: Campo, x: string) => { setCampi((y) => ({ ...y, [c]: x })); setErrori({}); };
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Correggere gli orari veri</h4>
      {!prova && (
        <form className="modulo modulo-largo" noValidate aria-labelledby={`${uid}-t`} onSubmit={(ev) => void guarda(ev)}>
          <p>Scrivi quando la squadra è arrivata, ha cominciato e ha finito davvero. L'orario concordato col paziente non cambia.</p>
          <Messaggio testo={errore} />
          <fieldset disabled={invio} className="filtri">
            <legend>Orari veri, nell'ora della sede</legend>
            {CAMPI.map(({ c, t }) => <CampoR key={c} id={`${uid}-${c}`} etichetta={t} tipo="datetime-local" valore={campi[c]} errore={errori[c]} suCambio={(x) => cambia(c, x)} />)}
            <Selezione id={`${uid}-motivo`} etichetta="Motivo" valore={motivo} vuota="Scegli il motivo" errore={errori.motivo} opzioni={MOTIVI_RETTIFICA} suCambio={(x) => { setMotivo(MOTIVI_RETTIFICA.find((m) => m.valore === x)?.valore ?? ""); setErrori({}); }} />
            <Nota id={`${uid}-nota`} etichetta={motivo === "altro" ? "Nota" : "Nota (facoltativa)"} valore={nota} suCambio={setNota} max={NOTA_MASSIMA} aiuto="Non scrivere informazioni sulla salute." />
          </fieldset>
          <div className="azioni sezione">
            <button type="submit" className="primaria" disabled={invio}>{invio ? "Controllo in corso…" : "Vedi che cosa cambia"}</button>
            <button type="button" disabled={invio} onClick={() => suChiudi(errore !== undefined)}>Chiudi senza correggere</button>
          </div>
        </form>
      )}
      {prova && (
        <>
          <h5 id={`${uid}-p`} tabIndex={-1} ref={titoloProva}>Che cosa cambia</h5>
          <Messaggio testo={errore} />
          <table>
            <caption>Gli orari di adesso e quelli corretti. Non è ancora cambiato niente.</caption>
            <thead><tr><th scope="col">Orario</th><th scope="col">Adesso</th><th scope="col">Dopo la correzione</th></tr></thead>
            <tbody>
              {CAMPI.map(({ c, t }) => <tr key={c}><th scope="row">{t}</th><td>{quandoSede(adesso[c], fuso)}</td><td>{quandoSede(prova.corpo[c], fuso)}</td></tr>)}
              <tr><th scope="row">Durata</th><td>{minuti(prova.dati.before.duration_s)}</td><td>{minuti(prova.dati.after.duration_s)}</td></tr>
              <tr><th scope="row">Inizio rispetto al concordato</th><td>{puntualita(prova.dati.before.start_delay_min)}</td><td>{puntualita(prova.dati.after.start_delay_min)}</td></tr>
            </tbody>
          </table>
          {prova.dati.overlaps.length > 0 && (
            <div className="messaggio attenzione">
              <p>Attenzione: con questi orari qualcuno della squadra risulta anche in un'altra visita. Puoi confermare lo stesso, se gli orari sbagliati sono quelli dell'altra.</p>
              <ul>{prova.dati.overlaps.map((o) => <li key={o.visit_id}>{o.service_name}, dal {quandoSede(o.arrived_at, fuso)} {o.ended_at ? `al ${quandoSede(o.ended_at, fuso)}` : "e ancora aperta"}</li>)}</ul>
            </div>
          )}
          <div className="azioni sezione">
            <button type="button" className="primaria" disabled={invio} onClick={() => void conferma()}>{invio ? "Salvataggio in corso…" : "Conferma la correzione"}</button>
            <button type="button" disabled={invio} onClick={torna}>Torna agli orari</button>
            <button type="button" disabled={invio} onClick={() => suChiudi(errore !== undefined)}>Chiudi senza correggere</button>
          </div>
        </>
      )}
    </section>
  );
}
