// Nuova richiesta di trasferimento (W-STA-002, DEC-72): la sede attiva (destinazione) chiede a un'altra sede una persona
// precisa o una figura (qualifica) per un periodo con fine. Per la persona si sceglie fra i candidati dell'altra sede:
// il server mostra solo codice, nome e qualifiche degli operatori attivi, e cosi fa questa pagina. Periodo nell'ora
// della sede attiva, inviato con offset. Prima l'anteprima, poi la conferma; l'esito solo dopo la risposta del server.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import type { ContestoOperatori } from "../operatori/contesto";
import { TESTO_RETE } from "../operatori/testi";
import { creaRichiesta, elencoCandidati, type Candidato, type NuovaRichiesta as Corpo, type Richiesta } from "./api";
import { daOraLocale, quandoSede } from "./ora";
import { FINE_PRIMA_INIZIO, ORA_INESISTENTE, PERIODO_INCOMPLETO, testoTrasferimento } from "./testi";

const PAGINE_CANDIDATI = 20;
type Anteprima = { corpo: Corpo; che: string; origine: string };

export default function NuovaRichiesta({ ctx, suTorna, suInviata }: { ctx: ContestoOperatori; suTorna(): void; suInviata(r: Richiesta): void }) {
  const { client, tenantId, siteId, fuso, sedi, sediStato, qualifiche, fallimento } = ctx;
  const uid = useId();
  const [origine, setOrigine] = useState("");
  const [modo, setModo] = useState<"persona" | "figura">("persona");
  const [persona, setPersona] = useState("");
  const [qualifica, setQualifica] = useState("");
  const [inizio, setInizio] = useState("");
  const [fine, setFine] = useState("");
  const [candidati, setCandidati] = useState<Candidato[] | "carico" | "errore" | undefined>();
  const [erroreCandidati, setErroreCandidati] = useState<string | undefined>();
  const [esito, setEsito] = useState<string | undefined>();
  const [anteprima, setAnteprima] = useState<Anteprima | undefined>();
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);

  const nomeSede = (id: string) => {
    const s = sedi.find((x) => x.id === id);
    return s ? `${s.name} (${s.code})` : "un'altra sede";
  };

  // Candidati dell'altra sede: una risposta di un'altra scelta di sede (o dopo l'uscita dalla pagina) non si applica mai.
  useEffect(() => {
    setPersona("");
    setErroreCandidati(undefined);
    if (!origine || modo !== "persona") return setCandidati(undefined);
    const c = new AbortController();
    setCandidati("carico");
    void (async () => {
      const tutti: Candidato[] = [];
      let cursore: string | undefined;
      for (let i = 0; i < PAGINE_CANDIDATI; i += 1) {
        const e = await elencoCandidati(client, tenantId, siteId, origine, cursore, c.signal);
        if (c.signal.aborted) return;
        if (e.tipo !== "ok") {
          setErroreCandidati(e.tipo === "rete" ? TESTO_RETE("Il caricamento delle persone") : fallimentoRef.current(e, "Il caricamento delle persone", testoTrasferimento));
          return setCandidati("errore");
        }
        tutti.push(...e.dati.items);
        cursore = e.dati.next ?? undefined;
        if (!cursore) break;
      }
      setCandidati(tutti);
    })().catch(() => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, origine, modo]);

  const reimposta = () => setAnteprima(undefined);
  const etichetta = (p: Candidato) => `${p.last_name} ${p.first_name} (${p.code}) – ${p.qualifications.length === 0 ? "nessuna qualifica" : p.qualifications.map((q) => q.label).join(", ")}`;

  function controlla(ev: FormEvent) {
    ev.preventDefault();
    setEsito(undefined);
    if (!origine) return setEsito("Errore: scegli la sede a cui chiedere l'operatore.");
    if (modo === "persona" && !persona) return setEsito("Errore: scegli la persona.");
    if (modo === "figura" && !qualifica) return setEsito("Errore: scegli la qualifica.");
    const da = daOraLocale(inizio, fuso);
    const a = daOraLocale(fine, fuso);
    if (da.tipo === "errore" || a.tipo === "errore") {
      const inesistente = (da.tipo === "errore" && da.motivo === "inesistente") || (a.tipo === "errore" && a.motivo === "inesistente");
      return setEsito(inesistente ? ORA_INESISTENTE : PERIODO_INCOMPLETO);
    }
    if (a.istante <= da.istante) return setEsito(FINE_PRIMA_INIZIO);
    const p = candidati && Array.isArray(candidati) ? candidati.find((x) => x.id === persona) : undefined;
    setAnteprima({
      corpo: { origin_site_id: origine, starts_at: da.iso, ends_at: a.iso, ...(modo === "persona" ? { operator_id: persona } : { qualification_id: qualifica }) },
      che: modo === "persona" ? `${p ? `${p.last_name} ${p.first_name} (${p.code})` : "la persona scelta"}` : `una figura con la qualifica ${qualifiche.find((q) => q.id === qualifica)?.label ?? ""}`,
      origine,
    });
  }

  async function invia() {
    if (!anteprima || invio) return;
    setInvio(true);
    setEsito(undefined);
    const e = await creaRichiesta(client, tenantId, siteId, anteprima.corpo);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") return suInviata(e.dati);
    setAnteprima(undefined);
    setEsito(e.tipo === "rete" ? TESTO_RETE("La richiesta") : fallimento(e, "La richiesta", testoTrasferimento));
  }

  const altre = sedi.filter((s) => s.id !== siteId);
  const attive = qualifiche.filter((q) => q.active);
  return (
    <section aria-labelledby={`${uid}-titolo`}>
      <button type="button" onClick={suTorna}>Torna alle richieste</button>
      <h3 id={`${uid}-titolo`} tabIndex={-1} ref={titolo}>Chiedi un operatore a un'altra sede</h3>
      <p>La richiesta resta in attesa finché la sede che cede l'operatore la accetta o la rifiuta. Gli orari sono quelli di {nomeSede(siteId)}.</p>
      <form className="modulo" onSubmit={controlla} aria-labelledby={`${uid}-titolo`}>
        {sediStato === "errore" && <p className="messaggio attenzione" role="alert">Attenzione: l'elenco delle sedi non è disponibile. Ricarica la pagina.</p>}
        <Messaggio testo={esito} />
        <Selezione id={`${uid}-origine`} etichetta="Sede a cui chiedere" valore={origine} suCambio={(v) => { setOrigine(v); reimposta(); }} vuota="Scegli una sede" opzioni={altre.map((s) => ({ valore: s.id, testo: `${s.name} (${s.code})` }))} />
        {altre.length === 0 && sediStato === "ok" && <p>Non ci sono altre sedi nel tuo ambito: non c'è nessuno a cui chiedere.</p>}
        <fieldset>
          <legend>Che cosa chiedi</legend>
          <label className="opzione"><input type="radio" name={`${uid}-modo`} checked={modo === "persona"} onChange={() => { setModo("persona"); reimposta(); }} />Una persona precisa</label>
          <label className="opzione"><input type="radio" name={`${uid}-modo`} checked={modo === "figura"} onChange={() => { setModo("figura"); reimposta(); }} />Una figura (una qualifica): sceglie l'altra sede chi mandare</label>
        </fieldset>
        {modo === "persona" && origine && (
          candidati === "carico" ? <p role="status">Caricamento delle persone…</p>
          : candidati === "errore" ? <Messaggio testo={erroreCandidati} />
          : Array.isArray(candidati) && candidati.length === 0 ? <p role="status">L'altra sede non ha operatori attivi da chiedere. Prova a chiedere una figura.</p>
          : Array.isArray(candidati) ? (
            <Selezione id={`${uid}-persona`} etichetta="Persona" valore={persona} suCambio={(v) => { setPersona(v); reimposta(); }} vuota="Scegli una persona" opzioni={candidati.map((p) => ({ valore: p.id, testo: etichetta(p) }))} aiuto="Dell'altra sede vedi solo codice, nome e qualifiche." />
          ) : null
        )}
        {modo === "persona" && !origine && <p>Scegli prima la sede: poi compare l'elenco delle persone.</p>}
        {modo === "figura" && (
          <Selezione id={`${uid}-qualifica`} etichetta="Qualifica" valore={qualifica} suCambio={(v) => { setQualifica(v); reimposta(); }} vuota="Scegli una qualifica" opzioni={attive.map((q) => ({ valore: q.id, testo: `${q.label} (${q.code})` }))} />
        )}
        <div className="campo">
          <label htmlFor={`${uid}-da`}>Inizio (ora di {nomeSede(siteId)})</label>
          <input id={`${uid}-da`} type="datetime-local" value={inizio} required onChange={(ev) => { setInizio(ev.target.value); reimposta(); }} />
        </div>
        <div className="campo">
          <label htmlFor={`${uid}-a`}>Fine (ora di {nomeSede(siteId)})</label>
          <input id={`${uid}-a`} type="datetime-local" value={fine} required onChange={(ev) => { setFine(ev.target.value); reimposta(); }} />
          <p className="aiuto">La fine è obbligatoria: il trasferimento torna da solo alla sede principale.</p>
        </div>
        {anteprima && (
          <p className="messaggio attenzione" role="alert">
            Attenzione: stai per chiedere a {nomeSede(anteprima.origine)} {anteprima.che}, dal {quandoSede(anteprima.corpo.starts_at, fuso)} al {quandoSede(anteprima.corpo.ends_at, fuso)} (ora di {nomeSede(siteId)}). Conferma per inviare la richiesta.
          </p>
        )}
        <div className="azioni">
          {anteprima ? (
            <button type="button" className="primaria" autoFocus disabled={invio} onClick={() => void invia()}>{invio ? "Invio in corso…" : "Invia la richiesta"}</button>
          ) : (
            <button type="submit" className="primaria" disabled={invio || !origine}>Controlla la richiesta</button>
          )}
          {anteprima && <button type="button" disabled={invio} onClick={() => setAnteprima(undefined)}>Modifica</button>}
        </div>
      </form>
    </section>
  );
}
