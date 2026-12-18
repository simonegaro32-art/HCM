// Dettaglio di un paziente (UI-REQ-01): anagrafica e domicilio, ognuno con If-Match sulla versione letta (412 = qualcuno
// ha modificato il paziente: si ricarica). Un domicilio diverso dal corrente crea una versione nuova e la vecchia resta
// nello storico, che qui e in sola lettura, dalla piu recente. Nessuno stato attivo/inattivo, nessun archivio (W-HUB-029).
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio } from "../componenti/moduli";
import { quandoSede } from "../trasferimenti/ora";
import { leggiPaziente, leggiStorico, modificaPaziente, type Indirizzo, type PazienteDettaglio } from "./api";
import type { ContestoPazienti } from "./contesto";
import CampiDomicilio, { aCorpo, CampoP, daIndirizzo, erroriDaCampi } from "./Domicilio";
import { AVVISO_OMONIMI, testoCampo, testoQualita, TESTO_RETE } from "./testi";

export default function Dettaglio({ ctx, id, esordio, suTorna, suCambiato }: { ctx: ContestoPazienti; id: string; esordio?: string | undefined; suTorna(): void; suCambiato(): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [p, setP] = useState<PazienteDettaglio | null>(null);
  const [storico, setStorico] = useState<Indirizzo[]>([]);
  const [storicoErrore, setStoricoErrore] = useState<string | undefined>();
  const [caricamento, setCaricamento] = useState<"carico" | "ok" | "errore">("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>(esordio);
  const [invio, setInvio] = useState(false);
  const [nome, setNome] = useState("");
  const [cognome, setCognome] = useState("");
  const [telefono, setTelefono] = useState("");
  const [dom, setDom] = useState(() => daIndirizzo(null));
  // errori separati: validare un modulo non cancella quelli ancora validi dell'altro
  const [erroriAna, setErroriAna] = useState<Record<string, string>>({});
  const [erroriDom, setErroriDom] = useState<Record<string, string>>({});
  const suNegatoRef = useRef(ctx.suNegato);
  suNegatoRef.current = ctx.suNegato;
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const caricato = p !== null;
  useEffect(() => { if (caricato) titolo.current?.focus(); }, [caricato]);

  const applicaStorico = useCallback((s: Awaited<ReturnType<typeof leggiStorico>>) => {
    if (s.tipo === "ok") {
      setStorico(s.dati.items.slice().sort((a, b) => Date.parse(b.effective_from) - Date.parse(a.effective_from)));
      setStoricoErrore(undefined);
    } else {
      setStorico([]);
      setStoricoErrore(s.tipo === "rete" ? TESTO_RETE("La lettura dello storico") : fallimento(s, "La lettura dello storico"));
    }
  }, [fallimento]);

  const ricarica = useCallback(async (segnale?: AbortSignal) => {
    const [e, s] = await Promise.all([leggiPaziente(client, tenantId, siteId, id, segnale), leggiStorico(client, tenantId, siteId, id, segnale)]);
    if (!viva.current || segnale?.aborted) return;
    if (e.tipo === "ok") {
      setP(e.dati);
      setNome(e.dati.first_name);
      setCognome(e.dati.last_name);
      setTelefono(e.dati.phone);
      setDom(daIndirizzo(e.dati.address));
      setErroriAna({});
      setErroriDom({});
      applicaStorico(s);
      setCaricamento("ok");
    } else {
      if (e.tipo === "problema" && e.problema.stato === 403) suNegatoRef.current();
      setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimento(e, "Il caricamento"));
      setCaricamento("errore");
    }
  }, [client, tenantId, siteId, id, fallimento, applicaStorico]);

  useEffect(() => {
    const c = new AbortController();
    void ricarica(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [ricarica]);

  /**
   * Scrive con la versione letta. Riuscito: la risposta del server (con la versione nuova) sostituisce subito il
   * paziente e solo i campi del modulo salvato; l'altro modulo tiene le modifiche non salvate. Poi si rilegge solo lo
   * storico; i pulsanti restano disattivati fino alla fine, cosi nessun secondo invio parte con una versione vecchia.
   * 412/409: si ricarica tutto (il messaggio lo dice). 428 e un errore del client: nessuna ricarica.
   */
  async function scrivi(modulo: "anagrafica" | "domicilio", azione: string, corpo: Parameters<typeof modificaPaziente>[5], riuscito: string) {
    if (invio || !p) return;
    setInvio(true);
    setErrore(undefined);
    setFatto(undefined);
    try {
      const e = await modificaPaziente(client, tenantId, siteId, id, p.version, corpo);
      if (!viva.current) return;
      if (e.tipo !== "ok") {
        const imposta = modulo === "anagrafica" ? setErroriAna : setErroriDom;
        if (e.tipo === "problema" && e.problema.stato === 422) imposta(erroriDaCampi(e.problema.campi, testoCampo));
        setErrore(e.tipo === "rete" ? TESTO_RETE(azione) : fallimento(e, azione));
        if (e.tipo === "problema" && [409, 412].includes(e.problema.stato)) await ricarica();
        return;
      }
      setP(e.dati);
      if (modulo === "anagrafica") {
        setNome(e.dati.first_name);
        setCognome(e.dati.last_name);
        setTelefono(e.dati.phone);
        setErroriAna({});
      } else {
        setDom(daIndirizzo(e.dati.address));
        setErroriDom({});
      }
      setFatto(`Fatto: ${riuscito}.`);
      suCambiato();
      const s = await leggiStorico(client, tenantId, siteId, id);
      if (viva.current) applicaStorico(s);
    } finally {
      if (viva.current) setInvio(false);
    }
  }

  async function salvaAnagrafica(ev: FormEvent) {
    ev.preventDefault();
    const err: Record<string, string> = {};
    if (!nome.trim()) err["first_name"] = "Scrivi il nome.";
    if (!cognome.trim()) err["last_name"] = "Scrivi il cognome.";
    if (telefono.trim().length < 3) err["phone"] = "Scrivi il telefono (almeno 3 caratteri).";
    setErroriAna(err);
    if (Object.keys(err).length) return setErrore("Errore: controlla i campi segnalati e riprova.");
    await scrivi("anagrafica", "La modifica dell'anagrafica", { first_name: nome.trim(), last_name: cognome.trim(), phone: telefono.trim() }, "anagrafica salvata");
  }

  async function salvaDomicilio(ev: FormEvent) {
    ev.preventDefault();
    const d = aCorpo(dom);
    if (!d.ok) {
      setErroriDom(d.errori);
      return setErrore("Errore: controlla i campi segnalati e riprova.");
    }
    setErroriDom({});
    await scrivi("domicilio", "Il salvataggio del domicilio", { address: d.corpo }, p?.address ? "domicilio salvato (il precedente resta nello storico)" : "domicilio salvato");
  }

  if (caricamento === "carico") return <p role="status">Caricamento del paziente…</p>;
  if (caricamento === "errore" || !p) {
    return (
      <section>
        <Messaggio testo={errore} />
        <button type="button" onClick={suTorna}>Torna all'elenco</button>
      </section>
    );
  }
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Paziente {p.last_name} {p.first_name}</h3>
      <div className="azioni sezione"><button type="button" onClick={suTorna}>Torna all'elenco</button></div>
      <Messaggio testo={errore} />
      <Messaggio testo={fatto} tipo="ok" />
      {p.homonym_ids.length > 0 && <Messaggio testo={`Attenzione: ${AVVISO_OMONIMI}`} />}

      <form className="modulo sezione" onSubmit={(ev) => void salvaAnagrafica(ev)} aria-labelledby={`${uid}-ana`} noValidate>
        <h4 id={`${uid}-ana`}>Anagrafica</h4>
        <CampoP id={`${uid}-nome`} etichetta="Nome" obbligatorio valore={nome} suCambio={setNome} errore={erroriAna["first_name"]} max={100} />
        <CampoP id={`${uid}-cognome`} etichetta="Cognome" obbligatorio valore={cognome} suCambio={setCognome} errore={erroriAna["last_name"]} max={100} />
        <CampoP id={`${uid}-tel`} etichetta="Telefono" tipo="tel" obbligatorio valore={telefono} suCambio={setTelefono} errore={erroriAna["phone"]} max={30} />
        <div className="azioni"><button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : "Salva anagrafica"}</button></div>
      </form>

      <form className="modulo sezione" onSubmit={(ev) => void salvaDomicilio(ev)} aria-label="Domicilio del paziente" noValidate>
        {p.address === null && <p>Nessun domicilio registrato. Compila via, civico e città per aggiungerlo.</p>}
        <p>Se cambi il domicilio, quello attuale passa nello storico e non si modifica più.</p>
        <CampiDomicilio ctx={ctx} valore={dom} suCambio={setDom} errori={erroriDom} disabilitato={invio} />
        <div className="azioni"><button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : "Salva domicilio"}</button></div>
      </form>

      <section className="sezione" aria-labelledby={`${uid}-storico`}>
        <h4 id={`${uid}-storico`}>Storico del domicilio</h4>
        <Messaggio testo={storicoErrore} />
        {!storicoErrore && storico.length === 0 && <p>Nessun domicilio nello storico.</p>}
        {storico.length > 0 && (
          <table>
            <caption>Versioni del domicilio, dalla più recente. Sola lettura. Orari nel fuso della sede.</caption>
            <thead><tr><th scope="col">Indirizzo</th><th scope="col">Dal</th><th scope="col">Fino al</th><th scope="col">Coordinate</th><th scope="col">Stato</th></tr></thead>
            <tbody>
              {storico.map((i) => (
                <tr key={i.id}>
                  <th scope="row">{i.street} {i.civic}, {i.city}{i.postal_code ? ` ${i.postal_code}` : ""}</th>
                  <td>{quandoSede(i.effective_from, fuso)}</td>
                  <td>{i.superseded_at ? quandoSede(i.superseded_at, fuso) : "—"}</td>
                  <td>{i.coordinates ? `est ${i.coordinates.east}, nord ${i.coordinates.north} (${testoQualita(i.geocode_quality)})` : "Non indicate"}</td>
                  <td>{i.current ? "Attuale" : "Precedente"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </section>
  );
}
