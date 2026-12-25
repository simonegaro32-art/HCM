// Nuova richiesta (UI-REQ-03): sede dal contesto (mai nel corpo), paziente scelto fra quelli della sede, prestazioni dal
// catalogo (una o piu righe), durata, posti e attrezzature in piu, data o ricorrenza, finestra oraria e priorita.
// La richiesta nasce in BOZZA: «Salva la bozza» non la invia alla pianificazione (si fa dal dettaglio, dopo l'avviso
// sui duplicati). Idempotency-Key: una per invio, riusata nei retry dello stesso corpo e rinnovata se il corpo cambia.
// Nessun «creata» prima della risposta del server; nessun dato del paziente in URL, console o archivi del browser.
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { elencoPrestazioni, elencoVoci } from "../cataloghi/api";
import { Messaggio, Selezione } from "../componenti/moduli";
import { elencoPazienti, leggiPaziente, type PazienteRiga } from "../pazienti/api";
import { oggiSede } from "../veicoli/calendario";
import { creaGestoreChiave, creaRichiesta } from "./api";
import { CampoR, ErroreCampo } from "./campi";
import type { ContestoRichieste } from "./contesto";
import { bozzaVuota, costruisciCorpo, MAX_RIGHE, rigaVuota, type BozzaRichiesta, type BozzaRiga, type Errori } from "./modello";
import RigaForm, { type Catalogo } from "./RigaForm";
import { PRIORITA, TESTO_RETE } from "./testi";
import { leggiBozza } from "../hub/api";
import StatoBozza from "../hub/StatoBozza";
import { useBozza } from "../hub/useBozza";

type Caricamento = "carico" | "ok" | "errore";

export default function Nuova({ ctx, bozzaIniziale, suTorna, suApri }: { ctx: ContestoRichieste; /** Bozza personale da riprendere. */ bozzaIniziale?: string | undefined; suTorna(): void; suApri(id: string, esordio: string): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [b, setB] = useState<BozzaRichiesta>(bozzaVuota);
  const [catalogo, setCatalogo] = useState<Catalogo | null>(null);
  const [cat, setCat] = useState<Caricamento>("carico");
  const [errCat, setErrCat] = useState<string | undefined>();
  const [pazienti, setPazienti] = useState<PazienteRiga[]>([]);
  const [scelto, setScelto] = useState<Pick<PazienteRiga, "id" | "first_name" | "last_name"> | null>(null);
  const [ripresa, setRipresa] = useState<"carico" | "ok" | "errore">(bozzaIniziale ? "carico" : "ok");
  const [errRipresa, setErrRipresa] = useState<string | undefined>();
  const salvataggio = useBozza({ client, tenantId, siteId });
  const { cambia: salvaDopo, riprendi: riprendiBozza } = salvataggio;
  /** Contenuto gia salvato sul server (o il modulo vuoto): non si scrive finche non cambia. */
  const salvato = useRef<BozzaRichiesta | null>(null);
  const [testoRicerca, setTestoRicerca] = useState("");
  const [errPaz, setErrPaz] = useState<string | undefined>();
  const [cercando, setCercando] = useState(false);
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [errori, setErrori] = useState<Errori>({});
  const viva = useRef(true);
  const genPaz = useRef(0);
  const titolo = useRef<HTMLHeadingElement>(null);
  const chiavi = useRef(creaGestoreChiave()).current;
  const prossimaRiga = useRef(2);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  const oggi = useMemo(() => oggiSede(Date.now(), fuso), [fuso]);

  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);

  // Si riprende una bozza: modulo com'era e paziente riletto dal server (il nome non sta nella bozza).
  useEffect(() => {
    if (!bozzaIniziale) return;
    const c = new AbortController();
    const l = { client, tenantId, siteId };
    void (async () => {
      const e = await leggiBozza(l, bozzaIniziale, c.signal);
      if (c.signal.aborted) return;
      if (e.tipo !== "ok" || !e.dati.new_request) {
        if (e.tipo !== "ok") fallimentoRef.current(e, "La lettura della bozza");
        setErrRipresa("Errore: la bozza non è stata letta. Torna indietro e riprova: il modulo qui sotto è vuoto.");
        return setRipresa("errore");
      }
      const n = e.dati.new_request;
      let paziente = n.paziente;
      if (paziente) {
        const p = await leggiPaziente(client, tenantId, siteId, paziente, c.signal);
        if (c.signal.aborted) return;
        if (p.tipo === "ok") setScelto(p.dati);
        else if (p.tipo !== "problema" || (p.problema.stato !== 403 && p.problema.stato !== 404)) {
          // non sappiamo nulla del paziente: la bozza resta com'e, non la si riscrive senza di lui
          if (p.tipo !== "rete") fallimentoRef.current(p, "La lettura del paziente");
          setErrRipresa("Errore: il paziente della bozza non è stato letto. Torna indietro e riprova: la bozza non è cambiata.");
          return setRipresa("errore");
        } else { paziente = ""; setErrRipresa("Attenzione: il paziente della bozza non è più disponibile. Sceglilo di nuovo."); }
      }
      const b2 = { ...n, paziente };
      prossimaRiga.current = Math.max(...b2.righe.map((x) => x.k)) + 1;
      salvato.current = b2;
      riprendiBozza(e.dati);
      setB(b2);
      setRipresa("ok");
    })().catch(() => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, bozzaIniziale, riprendiBozza]);
  useEffect(() => {
    if (ripresa !== "ok") return;
    salvato.current ??= b;
    if (salvato.current !== b) salvaDopo({ new_request: b });
  }, [b, ripresa, salvaDopo]);

  // Catalogo (prestazioni, qualifiche, attrezzature): solo voci attive; una prestazione senza revisione corrente non si sceglie.
  useEffect(() => {
    const c = new AbortController();
    setCat("carico");
    void Promise.all([elencoPrestazioni(client, tenantId, c.signal), elencoVoci(client, tenantId, "qualifiche", c.signal), elencoVoci(client, tenantId, "dotazioni", c.signal)]).then(([p, q, d]) => {
      if (c.signal.aborted) return;
      if (p.tipo === "ok" && q.tipo === "ok" && d.tipo === "ok") {
        setCatalogo({
          servizi: p.dati.filter((s) => s.active && s.current_revision).map((s) => ({ id: s.id, nome: s.name, durataS: s.current_revision!.duration_s })).sort((x, y) => x.nome.localeCompare(y.nome, "it")),
          qualifiche: q.dati.filter((v) => v.active).map((v) => ({ id: v.id, nome: v.label })),
          dotazioni: d.dati.filter((v) => v.active).map((v) => ({ id: v.id, nome: v.label })),
        });
        setCat("ok");
        return;
      }
      const primo = [p, q, d].find((x) => x.tipo !== "ok");
      if (primo?.tipo === "scaduta") fallimentoRef.current({ tipo: "scaduta" }, "La lettura del catalogo");
      setErrCat(primo?.tipo === "negato" ? "Errore: il tuo accesso non consente di leggere il catalogo delle prestazioni. Chiedilo alla Direzione." : primo?.tipo === "rete" ? TESTO_RETE("La lettura del catalogo") : "Errore: il catalogo delle prestazioni non è stato caricato. Riprova tra poco.");
      setCat("errore");
    }, () => undefined);
    return () => c.abort();
  }, [client, tenantId]);

  async function cercaPazienti(q: string) {
    const g = ++genPaz.current; // una risposta piu vecchia (anche il caricamento iniziale) non sovrascrive la ricerca
    setCercando(true);
    setErrPaz(undefined);
    const e = await elencoPazienti(client, tenantId, siteId, q);
    if (!viva.current || g !== genPaz.current) return;
    setCercando(false);
    if (e.tipo === "ok") setPazienti(e.dati.items);
    else setErrPaz(e.tipo === "rete" ? TESTO_RETE("La ricerca") : fallimento(e, "La ricerca del paziente"));
  }
  useEffect(() => {
    const c = new AbortController();
    const g = ++genPaz.current;
    setCercando(true);
    void elencoPazienti(client, tenantId, siteId, "", undefined, c.signal).then((e) => {
      if (c.signal.aborted || g !== genPaz.current) return;
      setCercando(false);
      if (e.tipo === "ok") setPazienti(e.dati.items);
      else setErrPaz(e.tipo === "rete" ? TESTO_RETE("Il caricamento dei pazienti") : fallimentoRef.current(e, "Il caricamento dei pazienti"));
    }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId]);

  const cambiaRiga = (r: BozzaRiga) => setB((x) => ({ ...x, righe: x.righe.map((y) => (y.k === r.k ? r : y)) }));

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    const o = costruisciCorpo(b, fuso);
    if (!o.ok) {
      setErrori(o.errori);
      return setErrore("Errore: controlla i campi segnalati e riprova.");
    }
    setErrori({});
    setErrore(undefined);
    setInvio(true);
    // stessa chiave se il corpo e identico a quello dell'invio precedente (retry), nuova se e cambiato
    const e = await creaRichiesta(client, tenantId, siteId, o.corpo, chiavi.per(o.corpo));
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") {
      return setErrore(e.tipo === "rete" ? "Attenzione: server non raggiungibile. Non sappiamo se la bozza è stata salvata: riprova con lo stesso pulsante, non si crea un doppione." : fallimento(e, "Il salvataggio della bozza"));
    }
    chiavi.azzera();
    void salvataggio.elimina(); // la richiesta esiste: la bozza personale non serve piu
    suApri(e.dati.id, "Fatto: bozza salvata. Controlla le righe e poi inviala per la pianificazione.");
  }

  return (
    <form className="modulo modulo-largo" onSubmit={(ev) => void invia(ev)} aria-labelledby={`${uid}-t`} noValidate>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Nuova richiesta</h3>
      <p>La richiesta viene salvata come bozza. La sede è quella attiva. Dalla bozza potrai inviarla alla pianificazione.</p>
      <Messaggio testo={errore} />
      <Messaggio testo={errRipresa} />
      {ripresa === "carico" && <p role="status">Caricamento della bozza…</p>}
      <StatoBozza stato={salvataggio.stato} fuso={fuso} />
      {cat === "carico" && <p role="status">Caricamento del catalogo…</p>}
      <Messaggio testo={errCat} />

      <fieldset className="sezione" disabled={invio || ripresa === "carico"}>
        <legend>Paziente</legend>
        {scelto ? (
          <p>Paziente scelto: <strong>{scelto.last_name} {scelto.first_name}</strong>{" "}
            <button type="button" onClick={() => { setScelto(null); setB((x) => ({ ...x, paziente: "" })); }}>Cambia paziente</button>
          </p>
        ) : (
          <>
            <div className="filtri" role="search" aria-label="Ricerca del paziente">
              <CampoR id={`${uid}-q`} etichetta="Cerca per nome, cognome o telefono" valore={testoRicerca} suCambio={setTestoRicerca} />
              <div className="azioni"><button type="button" disabled={cercando} onClick={() => void cercaPazienti(testoRicerca.trim())}>Cerca paziente</button></div>
            </div>
            <Messaggio testo={errPaz} />
            {cercando && <p role="status">Caricamento dei pazienti…</p>}
            {pazienti.length === 0 && !errPaz && !cercando && <p role="status">Nessun paziente trovato in questa sede. Crealo prima dalla pagina Pazienti.</p>}
            {pazienti.length > 0 && (
              <table>
                <caption>Pazienti della sede (primi risultati: restringi con la ricerca).</caption>
                <thead><tr><th scope="col">Cognome</th><th scope="col">Nome</th><th scope="col">Telefono</th><th scope="col">Azioni</th></tr></thead>
                <tbody>
                  {pazienti.map((p) => (
                    <tr key={p.id}>
                      <th scope="row">{p.last_name}</th><td>{p.first_name}</td><td>{p.phone}</td>
                      <td><button type="button" onClick={() => { setScelto(p); setB((x) => ({ ...x, paziente: p.id })); }}>Scegli {p.last_name} {p.first_name}</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
        <ErroreCampo id={`${uid}-paz-errore`} testo={errori["paziente"]} />
      </fieldset>

      <fieldset className="sezione" disabled={invio || ripresa === "carico"}>
        <legend>Priorità e scadenza</legend>
        <Selezione id={`${uid}-pri`} etichetta="Priorità" valore={b.priorita} suCambio={(v) => setB((x) => ({ ...x, priorita: v === "urgente" ? "urgente" : "ordinaria" }))} opzioni={PRIORITA.map((p) => ({ valore: p.valore, testo: p.testo }))} aiuto="Un'urgenza può far cominciare un po' più tardi una visita già confermata, ma solo se il suo paziente accetta." />
        <CampoR id={`${uid}-scad`} etichetta="Scadenza" tipo="datetime-local" facoltativo valore={b.scadenza} suCambio={(v) => setB((x) => ({ ...x, scadenza: v }))} errore={errori["scadenza"]} aiuto="Data e ora della sede, nel futuro." />
      </fieldset>

      {catalogo && (
        <>
          {b.righe.map((r, i) => (
            <RigaForm
              key={r.k} numero={i + 1} riga={r} catalogo={catalogo} errori={errori} oggi={oggi} disabilitato={invio || ripresa === "carico"}
              suCambio={cambiaRiga} puoTogliere={b.righe.length > 1} suTogli={() => setB((x) => ({ ...x, righe: x.righe.filter((y) => y.k !== r.k) }))}
            />
          ))}
          <ErroreCampo id={`${uid}-righe-errore`} testo={errori["righe"]} />
          <div className="azioni sezione">
            <button type="button" disabled={invio || b.righe.length >= MAX_RIGHE} onClick={() => { const k = prossimaRiga.current++; setB((x) => ({ ...x, righe: [...x.righe, rigaVuota(k)] })); }}>Aggiungi un'altra prestazione</button>
          </div>
        </>
      )}
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio || cat !== "ok" || ripresa === "carico"}>{invio ? "Salvataggio in corso…" : "Salva la bozza"}</button>
        <button type="button" disabled={invio} onClick={suTorna}>Annulla</button>
      </div>
    </form>
  );
}
