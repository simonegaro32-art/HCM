// Pagina «Sedi» (W-STA-002, HCM-09 UI-CFG-02) su `T/sites`: elenco delle sedi dell'ambito, creazione (solo la Direzione
// con la chiave su tutte le sedi, DEC-64/66) e modifica di nome, fuso e indirizzo (il codice non si cambia). Il server
// e autoritativo: la pagina offre le azioni a Direzione e Amministrativo e, se risponde 403, passa in sola lettura.
// Nessun «fatto» prima della risposta; If-Match con la versione letta; ricarica dopo 412/409. Nessun dato in storage.
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import { Campo, Messaggio } from "../componenti/moduli";
import { type Esito, type Problema } from "../operatori/api";
import { TESTO_RETE, testoProblema } from "../operatori/testi";
import { creaSede, elencoSediAzienda, leggiSede, modificaSede, type SedeDettaglio, type SedeElenco } from "../sedi/api";

type Schermata = { t: "elenco" } | { t: "nuova" } | { t: "modifica"; id: string };
type Testo = { testo: string; ok?: boolean } | undefined;

const CODICE_SEDE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/;
const AIUTO_CODICE = "Lettere, numeri, punto, trattino o trattino basso; fino a 32 caratteri. Dopo la creazione non si può cambiare.";
const AIUTO_FUSO = "Nome del fuso orario, ad esempio Europe/Rome. Decide l'ora con cui la sede vede turni e periodi.";
const PER_CAMPO: Record<string, string> = {
  code: `Il codice non è valido. ${AIUTO_CODICE}`,
  name: "Il nome non è valido: da 1 a 120 caratteri.",
  timezone: "Il fuso orario non è valido. Usa un nome come Europe/Rome.",
  address: "L'indirizzo non è valido: da 1 a 200 caratteri, oppure vuoto.",
  coordinates: "Le coordinate non sono valide: longitudine da -180 a 180, latitudine da -90 a 90.",
  x: "La longitudine non è valida: da -180 a 180 gradi.",
  y: "La latitudine non è valida: da -90 a 90 gradi.",
};
const AIUTO_COORD = "Gradi decimali, per esempio longitudine 12,4964 e latitudine 41,9028. Servono alla ricerca degli slot per calcolare i viaggi: senza le coordinate della sede la ricerca non propone orari. Lascia vuoti entrambi i campi per toglierle.";
const QUALITA: { valore: "manuale" | "alta" | "media" | "bassa"; testo: string }[] = [
  { valore: "manuale", testo: "Inserite a mano" },
  { valore: "alta", testo: "Precisione alta" },
  { valore: "media", testo: "Precisione media" },
  { valore: "bassa", testo: "Precisione bassa" },
];
type Qualita = (typeof QUALITA)[number]["valore"];

/** Coordinate scritte nel modulo -> corpo del PATCH. `vuote` = entrambe vuote (si tolgono); errore = testo per l'utente. */
export function leggiCoordinate(x: string, y: string, qualita: Qualita): { tipo: "vuote" } | { tipo: "ok"; x: number; y: number; quality: Qualita } | { tipo: "errore"; testo: string } {
  const num = (t: string) => (/^-?\d+([.,]\d+)?$/.test(t.trim()) ? Number(t.trim().replace(",", ".")) : null);
  if (!x.trim() && !y.trim()) return { tipo: "vuote" };
  if (!x.trim() || !y.trim()) return { tipo: "errore", testo: "Scrivi sia la longitudine sia la latitudine, oppure lascia vuoti entrambi i campi." };
  const nx = num(x);
  const ny = num(y);
  if (nx === null || nx < -180 || nx > 180) return { tipo: "errore", testo: PER_CAMPO["x"]! };
  if (ny === null || ny < -90 || ny > 90) return { tipo: "errore", testo: PER_CAMPO["y"]! };
  return { tipo: "ok", x: nx, y: ny, quality: qualita };
}

function testoSede(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente di creare o modificare sedi. Se ti serve, chiedilo alla Direzione.";
  if (p.stato === 409 && p.code === "codice_sede_esistente") return "Errore: esiste già una sede con questo codice (anche con maiuscole diverse). Scegli un altro codice.";
  if (p.stato === 412 || p.stato === 428) return "Errore: la sede è stata modificata da un'altra persona. Abbiamo ricaricato i dati: controlla e riprova.";
  if (p.stato === 404) return "Errore: la sede non è più disponibile per il tuo accesso. Torna all'elenco.";
  if (p.stato === 422) return `Errore: ${p.campi.map((c) => PER_CAMPO[c.campo] ?? PER_CAMPO[c.campo.split(".").at(-1) ?? ""]).find(Boolean) ?? "i dati inseriti non sono validi. Controllali e riprova."}`;
  return testoProblema(p, azione);
}

export default function Sedi({ client, profilo, sessioneScaduta, suSediCambiate }: { client: Client; profilo: Profilo; sessioneScaduta(): void; suSediCambiate(): void }) {
  const tenantId = profilo.tenant_id;
  const uid = useId();
  const [schermata, setSchermata] = useState<Schermata>({ t: "elenco" });
  const [sedi, setSedi] = useState<SedeElenco[]>([]);
  const [caricamento, setCaricamento] = useState<"carico" | "ok" | "errore">("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [esito, setEsito] = useState<Testo>();
  const [giro, setGiro] = useState(0);
  const [negato, setNegato] = useState(false);
  const sessioneRef = useRef(sessioneScaduta);
  sessioneRef.current = sessioneScaduta;

  const fallimento = useCallback((e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string => {
    if (e.tipo === "scaduta") {
      sessioneRef.current();
      return "Sessione scaduta. Accedi di nuovo.";
    }
    if (e.tipo === "rete") return TESTO_RETE(azione);
    if (e.problema.stato === 403) setNegato(true);
    return testoSede(e.problema, azione);
  }, []);

  useEffect(() => {
    if (schermata.t !== "elenco") return;
    const c = new AbortController();
    setCaricamento("carico");
    setErrore(undefined);
    setSedi([]);
    void elencoSediAzienda(client, tenantId, c.signal).then(
      (e) => {
        if (c.signal.aborted) return;
        if (e.tipo === "ok") {
          setSedi(e.dati.items);
          setCaricamento("ok");
        } else {
          setErrore(fallimento(e, "Il caricamento delle sedi"));
          setCaricamento("errore");
        }
      },
      () => undefined,
    );
    return () => c.abort();
  }, [client, tenantId, giro, schermata.t, fallimento]);

  const puoCreare = profilo.role === "direzione" && !negato;
  const puoModificare = (profilo.role === "direzione" || profilo.role === "amministrativo") && !negato;
  const torna = (testo?: Testo) => {
    setSchermata({ t: "elenco" });
    setEsito(testo);
    setGiro((n) => n + 1);
  };
  return (
    <section aria-labelledby={`${uid}-titolo`}>
      <h2 id={`${uid}-titolo`}>Sedi</h2>
      <p>Le sedi dell'azienda nel tuo ambito. Il codice di una sede non si cambia; nulla si cancella.</p>
      {!puoModificare && <p className="messaggio">Sola lettura: le sedi le modificano la Direzione e l'Amministrativo con la delega di configurazione sulla sede.</p>}
      {schermata.t === "elenco" && (
        <>
          {puoCreare && <div className="azioni sezione"><button type="button" className="primaria" onClick={() => { setEsito(undefined); setSchermata({ t: "nuova" }); }}>Nuova sede</button></div>}
          <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
          <Messaggio testo={errore} />
          {caricamento === "carico" && <p role="status">Caricamento delle sedi…</p>}
          {caricamento === "ok" && sedi.length === 0 && <p role="status">Nessuna sede nel tuo ambito. {puoCreare ? "Usa «Nuova sede» per aggiungere la prima." : "Se ti serve, chiedilo alla Direzione."}</p>}
          {sedi.length > 0 && (
            <table>
              <caption>Sedi dell'azienda</caption>
              <thead><tr><th scope="col">Codice</th><th scope="col">Nome</th><th scope="col">Fuso orario</th><th scope="col">Azioni</th></tr></thead>
              <tbody>
                {sedi.map((s) => (
                  <tr key={s.id}>
                    <th scope="row">{s.code}</th>
                    <td>{s.name}</td>
                    <td>{s.timezone}</td>
                    <td>{puoModificare ? <button type="button" onClick={() => { setEsito(undefined); setSchermata({ t: "modifica", id: s.id }); }}>Modifica {s.name}</button> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      {schermata.t === "nuova" && (
        <Nuova client={client} tenantId={tenantId} fallimento={fallimento} suTorna={() => torna()} suCreata={(s) => { suSediCambiate(); torna({ testo: `Fatto: sede ${s.name} (${s.code}) creata.`, ok: true }); }} />
      )}
      {schermata.t === "modifica" && (
        <Modifica key={schermata.id} client={client} tenantId={tenantId} id={schermata.id} fallimento={fallimento} suTorna={() => torna()} suSalvata={(s) => { suSediCambiate(); torna({ testo: `Fatto: sede ${s.name} (${s.code}) aggiornata.`, ok: true }); }} />
      )}
    </section>
  );
}

type Fallimento = (e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string) => string;

function Nuova({ client, tenantId, fallimento, suTorna, suCreata }: { client: Client; tenantId: string; fallimento: Fallimento; suTorna(): void; suCreata(s: SedeDettaglio): void }) {
  const uid = useId();
  const [codice, setCodice] = useState("");
  const [nome, setNome] = useState("");
  const [fuso, setFuso] = useState("Europe/Rome");
  const [indirizzo, setIndirizzo] = useState("");
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<string | undefined>();
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    if (!CODICE_SEDE.test(codice.trim())) return setEsito(`Errore: ${PER_CAMPO["code"]}`);
    setInvio(true);
    setEsito(undefined);
    const e = await creaSede(client, tenantId, { code: codice.trim(), name: nome.trim(), timezone: fuso.trim(), ...(indirizzo.trim() ? { address: indirizzo.trim() } : {}) });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") suCreata(e.dati);
    else setEsito(fallimento(e, "La creazione"));
  }
  return (
    <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby={`${uid}-t`}>
      <button type="button" onClick={suTorna}>Torna all'elenco</button>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Nuova sede</h3>
      <p>La nuova sede entra nell'ambito di chi ha accesso a tutte le sedi.</p>
      <Messaggio testo={esito} />
      <Campo id={`${uid}-codice`} etichetta="Codice della sede" valore={codice} suCambio={setCodice} aiuto={AIUTO_CODICE} />
      <Campo id={`${uid}-nome`} etichetta="Nome" valore={nome} suCambio={setNome} />
      <Campo id={`${uid}-fuso`} etichetta="Fuso orario" valore={fuso} suCambio={setFuso} aiuto={AIUTO_FUSO} />
      <div className="campo">
        <label htmlFor={`${uid}-indirizzo`}>Indirizzo (facoltativo)</label>
        <input id={`${uid}-indirizzo`} type="text" maxLength={200} value={indirizzo} autoComplete="off" onChange={(ev) => setIndirizzo(ev.target.value)} />
      </div>
      <button type="submit" className="primaria" disabled={invio || !codice.trim() || !nome.trim() || !fuso.trim()}>{invio ? "Creazione in corso…" : "Crea la sede"}</button>
    </form>
  );
}

function Modifica({ client, tenantId, id, fallimento, suTorna, suSalvata }: { client: Client; tenantId: string; id: string; fallimento: Fallimento; suTorna(): void; suSalvata(s: SedeDettaglio): void }) {
  const uid = useId();
  const [sede, setSede] = useState<SedeDettaglio | "carico" | { errore: string }>("carico");
  const [nome, setNome] = useState("");
  const [fuso, setFuso] = useState("");
  const [indirizzo, setIndirizzo] = useState("");
  const [cx, setCx] = useState("");
  const [cy, setCy] = useState("");
  const [cq, setCq] = useState<Qualita>("manuale");
  const [conferma, setConferma] = useState(false);
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<string | undefined>();
  const [giro, setGiro] = useState(0);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  // Lettura della sede (la versione per If-Match viene da qui); le risposte di una lettura superata si scartano.
  useEffect(() => {
    const c = new AbortController();
    void leggiSede(client, tenantId, id, c.signal).then(
      (e) => {
        if (c.signal.aborted) return;
        if (e.tipo === "ok") {
          setSede(e.dati);
          setNome(e.dati.name);
          setFuso(e.dati.timezone);
          setIndirizzo(e.dati.address ?? "");
          setCx(e.dati.coordinates ? String(e.dati.coordinates.x) : "");
          setCy(e.dati.coordinates ? String(e.dati.coordinates.y) : "");
          setCq(e.dati.coordinates?.quality ?? "manuale");
          setConferma(false);
        } else setSede({ errore: e.tipo === "rete" ? TESTO_RETE("Il caricamento della sede") : fallimentoRef.current(e, "Il caricamento della sede") });
      },
      () => undefined,
    );
    return () => c.abort();
  }, [client, tenantId, id, giro]);
  const pronta = typeof sede === "object" && "id" in sede;
  useEffect(() => { if (pronta) titolo.current?.focus(); }, [pronta]);

  if (sede === "carico") return <p role="status">Caricamento della sede…</p>;
  if ("errore" in sede) return (<><Messaggio testo={sede.errore} /><button type="button" onClick={suTorna}>Torna all'elenco</button></>);

  const coord = leggiCoordinate(cx, cy, cq);
  const prima = sede.coordinates ?? null;
  const coordCambiate = coord.tipo === "vuote" ? prima !== null : coord.tipo === "ok" && (!prima || prima.x !== coord.x || prima.y !== coord.y || prima.quality !== coord.quality);
  const corpo = {
    ...(coord.tipo === "ok" && coordCambiate ? { coordinates: { x: coord.x, y: coord.y, quality: coord.quality } } : {}),
    ...(coord.tipo === "vuote" && coordCambiate ? { coordinates: null } : {}),
    ...(nome.trim() !== sede.name ? { name: nome.trim() } : {}),
    ...(fuso.trim() !== sede.timezone ? { timezone: fuso.trim() } : {}),
    ...(indirizzo.trim() !== (sede.address ?? "") ? { address: indirizzo.trim() || null } : {}),
  };
  const modificato = Object.keys(corpo).length > 0;
  const cambiaFuso = "timezone" in corpo;

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio || !modificato || !pronta) return;
    if (cambiaFuso && !conferma) return setConferma(true);
    setInvio(true);
    setEsito(undefined);
    const e = await modificaSede(client, tenantId, id, (sede as SedeDettaglio).version, corpo);
    if (!viva.current) return;
    setInvio(false);
    setConferma(false);
    if (e.tipo === "ok") return suSalvata(e.dati);
    setEsito(fallimento(e, "La modifica"));
    if (e.tipo === "problema" && [404, 409, 412, 428].includes(e.problema.stato)) setGiro((n) => n + 1);
  }
  return (
    <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby={`${uid}-t`}>
      <button type="button" onClick={suTorna}>Torna all'elenco</button>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Sede {sede.name}</h3>
      <dl className="valori"><div><dt>Codice (non si cambia)</dt><dd>{sede.code}</dd></div></dl>
      <Messaggio testo={esito} />
      <Campo id={`${uid}-nome`} etichetta="Nome" valore={nome} suCambio={(v) => { setNome(v); setConferma(false); }} />
      <Campo id={`${uid}-fuso`} etichetta="Fuso orario" valore={fuso} suCambio={(v) => { setFuso(v); setConferma(false); }} aiuto={AIUTO_FUSO} />
      <div className="campo">
        <label htmlFor={`${uid}-indirizzo`}>Indirizzo (facoltativo)</label>
        <input id={`${uid}-indirizzo`} type="text" maxLength={200} value={indirizzo} autoComplete="off" onChange={(ev) => { setIndirizzo(ev.target.value); setConferma(false); }} />
        <p className="aiuto">Se lo svuoti, l'indirizzo viene tolto.</p>
      </div>
      <fieldset>
        <legend>Coordinate della sede (facoltative)</legend>
        <p className="aiuto">{AIUTO_COORD}</p>
        <Campo id={`${uid}-cx`} etichetta="Longitudine (gradi est)" valore={cx} suCambio={(v) => { setCx(v); setConferma(false); }} required={false} />
        <Campo id={`${uid}-cy`} etichetta="Latitudine (gradi nord)" valore={cy} suCambio={(v) => { setCy(v); setConferma(false); }} required={false} />
        <div className="campo">
          <label htmlFor={`${uid}-cq`}>Qualità delle coordinate</label>
          <select id={`${uid}-cq`} value={cq} onChange={(ev) => { setCq(QUALITA.find((q) => q.valore === ev.target.value)?.valore ?? "manuale"); setConferma(false); }}>
            {QUALITA.map((q) => <option key={q.valore} value={q.valore}>{q.testo}</option>)}
          </select>
        </div>
        {coord.tipo === "errore" && <p className="messaggio errore">Errore: {coord.testo}</p>}
        {coord.tipo === "vuote" && <p className="aiuto">{prima ? "Le coordinate verranno tolte: la ricerca degli slot non potrà proporre orari." : "Nessuna coordinata: la ricerca degli slot non potrà proporre orari."}</p>}
      </fieldset>
      {conferma && (
        <p className="messaggio attenzione" role="alert">
          Attenzione: cambiando il fuso orario cambia l'ora con cui questa sede vede turni, richieste e trasferimenti; gli istanti già registrati non cambiano. Conferma per procedere.
        </p>
      )}
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio || !modificato || !nome.trim() || !fuso.trim() || coord.tipo === "errore"}>
          {invio ? "Salvataggio in corso…" : conferma ? "Conferma il cambio di fuso" : cambiaFuso ? "Controlla il cambio di fuso" : "Salva la sede"}
        </button>
        {conferma && <button type="button" onClick={() => setConferma(false)}>Annulla</button>}
      </div>
    </form>
  );
}
