// «Richieste di trasferimento» della sede attiva (W-STA-002, DEC-72/73, HCM-09 UI-RES-02): richieste in arrivo (la sede
// e l'origine: accetta o rifiuta) e in uscita (la sede e la destinazione: ritira), con filtro di stato. Il server e
// autoritativo: permessi, scadenza («scaduta» come la calcola lui) e concorrenza; ogni decisione usa If-Match e mostra
// l'esito solo dopo la risposta. Il rifiuto non chiede alcun motivo (DEC-73 C). Le risposte di un filtro, di una
// direzione o di una sede superati si scartano (AbortController e contatore di generazione).
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { elencoOperatori, type Operatore } from "../operatori/api";
import { etichettaQualifica, type ContestoOperatori } from "../operatori/contesto";
import { TESTO_RETE } from "../operatori/testi";
import NuovaRichiesta from "./NuovaRichiesta";
import {
  accettaRichiesta, elencoCandidati, elencoRichieste, rifiutaRichiesta, ritiraRichiesta,
  type DirezioneRichieste, type Richiesta, type StatoRichiesta,
} from "./api";
import { quandoSede } from "./ora";
import { STATO_RICHIESTA, testoTrasferimento } from "./testi";

type Azione = { id: string; tipo: "accetta" | "rifiuta" | "ritira" };
type Testo = { testo: string; ok?: boolean } | undefined;

const STATI: StatoRichiesta[] = ["in_attesa", "accettata", "rifiutata", "ritirata", "scaduta"];
const PAGINE_NOMI = 10;

export default function Richieste({ ctx, suCambiato }: { ctx: ContestoOperatori; suCambiato(): void }) {
  const { client, tenantId, siteId, fuso, sedi, qualifiche, fallimento } = ctx;
  const uid = useId();
  const [vista, setVista] = useState<"elenco" | "nuova">("elenco");
  const [direzione, setDirezione] = useState<DirezioneRichieste>("in");
  const [stato, setStato] = useState<string>("in_attesa");
  const [righe, setRighe] = useState<Richiesta[]>([]);
  const [seguente, setSeguente] = useState<string | null>(null);
  const [quando, setQuando] = useState<string | undefined>();
  const [caricamento, setCaricamento] = useState<"carico" | "ok" | "errore">("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [esito, setEsito] = useState<Testo>();
  const [piu, setPiu] = useState(false);
  const [giro, setGiro] = useState(0);
  const [azione, setAzione] = useState<Azione | undefined>();
  const [scelto, setScelto] = useState("");
  const [invio, setInvio] = useState(false);
  const [operatoriSede, setOperatoriSede] = useState<Operatore[] | "carico" | "errore">("carico");
  const [candidati, setCandidati] = useState<Map<string, string>>(new Map());
  const generazione = useRef(0);
  const viva = useRef(true);
  const pannello = useRef<HTMLDivElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  const suNegatoRef = useRef(ctx.suNegato);
  suNegatoRef.current = ctx.suNegato;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const nomeSede = (id: string) => {
    const s = sedi.find((x) => x.id === id);
    return s ? `${s.name} (${s.code})` : "un'altra sede";
  };

  // Elenco: al cambio di direzione o di stato (o dopo una decisione) la lista precedente si chiude subito.
  useEffect(() => {
    if (vista !== "elenco") return;
    const c = new AbortController();
    generazione.current += 1;
    setCaricamento("carico");
    setErrore(undefined);
    setRighe([]);
    setSeguente(null);
    setPiu(false); // una pagina in arrivo per un filtro superato non deve bloccare il pulsante
    setAzione(undefined);
    void elencoRichieste(client, tenantId, siteId, { direzione, stato: STATI.find((x) => x === stato) }, c.signal).then(
      (e) => {
        if (c.signal.aborted) return;
        if (e.tipo === "ok") {
          setRighe(e.dati.items);
          setSeguente(e.dati.next);
          setQuando(e.dati.asOf);
          setCaricamento("ok");
        } else {
          if (e.tipo === "problema" && e.problema.stato === 403) suNegatoRef.current();
          setErrore(e.tipo === "rete" ? TESTO_RETE("L'elenco") : fallimentoRef.current(e, "Il caricamento dell'elenco", testoTrasferimento));
          setCaricamento("errore");
        }
      },
      () => undefined,
    );
    return () => c.abort();
  }, [client, tenantId, siteId, direzione, stato, giro, vista]);

  async function altri() {
    if (!seguente || piu) return;
    setPiu(true);
    const mia = generazione.current;
    const e = await elencoRichieste(client, tenantId, siteId, { direzione, stato: STATI.find((x) => x === stato), cursore: seguente });
    if (!viva.current || mia !== generazione.current) return;
    setPiu(false);
    if (e.tipo === "ok") {
      setRighe((r) => [...r, ...e.dati.items.filter((n) => !r.some((x) => x.id === n.id))]);
      setSeguente(e.dati.next);
    } else setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimento(e, "Il caricamento", testoTrasferimento));
  }

  // Operatori della sede (nomi delle richieste in arrivo e scelta della persona nelle richieste di figura): al meglio,
  // un errore lascia solo i nomi mancanti.
  useEffect(() => {
    const c = new AbortController();
    setOperatoriSede("carico");
    void (async () => {
      const tutti: Operatore[] = [];
      let cursore: string | undefined;
      for (let i = 0; i < PAGINE_NOMI; i += 1) {
        const e = await elencoOperatori(client, tenantId, siteId, { stato: "attivo", cursore }, c.signal);
        if (c.signal.aborted) return;
        if (e.tipo !== "ok") return setOperatoriSede("errore");
        tutti.push(...e.dati.items);
        cursore = e.dati.next ?? undefined;
        if (!cursore) break;
      }
      setOperatoriSede(tutti);
    })().catch(() => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId]);

  // Richieste in uscita per una persona: il nome viene dai candidati della sede di origine (solo codice e nome).
  const origini = [...new Set(righe.filter((r) => direzione === "out" && r.operator_id).map((r) => r.origin_site_id))].sort().join();
  useEffect(() => {
    setCandidati(new Map());
    if (!origini) return;
    const c = new AbortController();
    void (async () => {
      const nomi = new Map<string, string>();
      for (const origine of origini.split(",")) {
        let cursore: string | undefined;
        for (let i = 0; i < PAGINE_NOMI; i += 1) {
          const e = await elencoCandidati(client, tenantId, siteId, origine, cursore, c.signal);
          if (c.signal.aborted) return;
          if (e.tipo !== "ok") break;
          for (const p of e.dati.items) nomi.set(p.id, `${p.last_name} ${p.first_name} (${p.code})`);
          cursore = e.dati.next ?? undefined;
          if (!cursore) break;
        }
      }
      setCandidati(nomi);
    })().catch(() => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, origini]);

  useEffect(() => { if (azione) pannello.current?.focus(); }, [azione]);

  const persona = (r: Richiesta) => {
    if (r.qualification_id) return `Una figura: ${etichettaQualifica(qualifiche, r.qualification_id, "qualifica")}`;
    const nome = r.operator_id && (direzione === "out" ? candidati.get(r.operator_id) : Array.isArray(operatoriSede) ? operatoriSede.filter((o) => o.id === r.operator_id).map((o) => `${o.last_name} ${o.first_name} (${o.code})`)[0] : undefined);
    return nome ? `Persona: ${nome}` : "Una persona precisa (nome non disponibile)";
  };

  const idonei = (r: Richiesta) =>
    Array.isArray(operatoriSede)
      ? operatoriSede.filter((o) => o.status === "attivo" && o.main_site_id === siteId && o.qualifications.some((q) => q.qualification_id === r.qualification_id))
      : [];

  async function decidi(r: Richiesta, tipo: Azione["tipo"]) {
    if (invio) return;
    setInvio(true);
    setEsito(undefined);
    const nome = tipo === "accetta" ? "L'accettazione" : tipo === "rifiuta" ? "Il rifiuto" : "Il ritiro";
    const e =
      tipo === "accetta"
        ? await accettaRichiesta(client, tenantId, siteId, r.id, r.version, r.qualification_id ? scelto : undefined)
        : tipo === "rifiuta"
          ? await rifiutaRichiesta(client, tenantId, siteId, r.id, r.version)
          : await ritiraRichiesta(client, tenantId, siteId, r.id, r.version);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      const nuova = "request" in e.dati ? e.dati.request : e.dati;
      setRighe((v) => v.map((x) => (x.id === nuova.id ? nuova : x)));
      setAzione(undefined);
      setScelto("");
      setEsito({
        testo: tipo === "accetta" ? `Fatto: richiesta accettata. Il trasferimento verso ${nomeSede(r.destination_site_id)} è registrato.` : tipo === "rifiuta" ? "Fatto: richiesta rifiutata." : "Fatto: richiesta ritirata.",
        ok: true,
      });
      suCambiato();
    } else {
      setEsito({ testo: e.tipo === "rete" ? TESTO_RETE(nome) : fallimento(e, nome, testoTrasferimento) });
      // 404, 409 e 412: la richiesta non e piu quella che si vedeva, si rilegge (il messaggio resta).
      if (e.tipo === "problema" && [404, 409, 412, 428].includes(e.problema.stato)) setGiro((n) => n + 1);
      else if (e.tipo === "problema" && e.problema.stato === 403) setAzione(undefined);
    }
  }

  const ora = quando ? new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(quando)) : undefined;
  const corrente = azione ? righe.find((r) => r.id === azione.id) : undefined;

  if (vista === "nuova") {
    return (
      <NuovaRichiesta
        ctx={ctx}
        suTorna={() => setVista("elenco")}
        suInviata={(r) => {
          setDirezione("out");
          setStato("in_attesa");
          setGiro((n) => n + 1);
          setVista("elenco");
          setEsito({ testo: `Fatto: richiesta inviata a ${nomeSede(r.origin_site_id)}. Resta in attesa finché quella sede decide.`, ok: true });
          suCambiato();
        }}
      />
    );
  }
  return (
    <section aria-labelledby={`${uid}-titolo`}>
      <h3 id={`${uid}-titolo`}>Richieste di trasferimento</h3>
      <p>Un trasferimento temporaneo parte solo quando la sede che cede l'operatore accetta. Gli orari sono quelli della sede {nomeSede(siteId)}.</p>
      <div className="filtri" role="group" aria-label="Filtri delle richieste">
        <Selezione
          id={`${uid}-direzione`}
          etichetta="Quali richieste"
          valore={direzione}
          suCambio={(v) => { setDirezione(v === "out" ? "out" : "in"); setEsito(undefined); }}
          opzioni={[{ valore: "in", testo: "In arrivo: altre sedi chiedono un nostro operatore" }, { valore: "out", testo: "In uscita: noi chiediamo un operatore ad altre sedi" }]}
        />
        <Selezione id={`${uid}-stato`} etichetta="Stato" valore={stato} suCambio={(v) => { setStato(v); setEsito(undefined); }} vuota="Tutti" opzioni={STATI.map((x) => ({ valore: x, testo: STATO_RICHIESTA[x] }))} />
      </div>
      <div className="azioni sezione"><button type="button" className="primaria" onClick={() => { setEsito(undefined); setVista("nuova"); }}>Chiedi un operatore a un'altra sede</button></div>
      <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
      <Messaggio testo={errore} />
      {caricamento === "carico" && <p role="status">Caricamento delle richieste…</p>}
      {caricamento === "ok" && righe.length === 0 && (
        <p role="status">
          {direzione === "in"
            ? stato ? `Nessuna richiesta in arrivo con stato «${STATO_RICHIESTA[stato as StatoRichiesta] ?? ""}». Cambia o togli il filtro.` : "Nessuna richiesta in arrivo: nessuna sede ha chiesto un operatore di questa sede."
            : stato ? `Nessuna richiesta in uscita con stato «${STATO_RICHIESTA[stato as StatoRichiesta] ?? ""}». Cambia o togli il filtro.` : "Nessuna richiesta in uscita. Usa «Chiedi un operatore a un'altra sede» per farne una."}
        </p>
      )}
      {azione && corrente && (
        <div className="conferma" role="group" aria-labelledby={`${uid}-conferma`} tabIndex={-1} ref={pannello}>
          <h4 id={`${uid}-conferma`}>{azione.tipo === "accetta" ? "Accettare la richiesta" : azione.tipo === "rifiuta" ? "Rifiutare la richiesta" : "Ritirare la richiesta"}</h4>
          <p>
            {persona(corrente)}, {direzione === "in" ? `verso ${nomeSede(corrente.destination_site_id)}` : `da ${nomeSede(corrente.origin_site_id)}`}, dal {quandoSede(corrente.starts_at, fuso)} al {quandoSede(corrente.ends_at, fuso)}.
          </p>
          {azione.tipo === "accetta" && corrente.qualification_id && (
            idonei(corrente).length === 0 ? (
              <p className="messaggio attenzione" role="alert">
                {operatoriSede === "carico" ? "Attenzione: caricamento degli operatori in corso." : operatoriSede === "errore" ? "Attenzione: l'elenco degli operatori non è disponibile, quindi non si può scegliere la persona. Ricarica la pagina." : "Attenzione: nessun operatore attivo di questa sede ha la qualifica richiesta: non puoi accettare. Puoi rifiutare la richiesta."}
              </p>
            ) : (
              <Selezione id={`${uid}-persona`} etichetta="Persona da trasferire" valore={scelto} suCambio={setScelto} vuota="Scegli una persona" opzioni={idonei(corrente).map((o) => ({ valore: o.id, testo: `${o.last_name} ${o.first_name} (${o.code})` }))} aiuto="Il server controlla che abbia la qualifica per tutto il periodo." />
            )
          )}
          {azione.tipo === "rifiuta" && <p>Il rifiuto non richiede alcun motivo.</p>}
          {azione.tipo === "accetta" && <p>Accettando, l'operatore passa all'altra sede per il periodo indicato; la sua sede principale resta questa.</p>}
          <div className="azioni">
            <button
              type="button"
              className="primaria"
              disabled={invio || (azione.tipo === "accetta" && Boolean(corrente.qualification_id) && !scelto)}
              onClick={() => void decidi(corrente, azione.tipo)}
            >
              {invio ? "Operazione in corso…" : azione.tipo === "accetta" ? "Conferma l'accettazione" : azione.tipo === "rifiuta" ? "Conferma il rifiuto" : "Conferma il ritiro"}
            </button>
            <button type="button" disabled={invio} onClick={() => { setAzione(undefined); setScelto(""); }}>Indietro</button>
          </div>
        </div>
      )}
      {righe.length > 0 && (
        <table>
          <caption>{direzione === "in" ? "Richieste in arrivo" : "Richieste in uscita"} (ora di {nomeSede(siteId)}{ora ? `, aggiornato alle ${ora}` : ""})</caption>
          <thead><tr>
            <th scope="col">Che cosa</th><th scope="col">{direzione === "in" ? "Verso la sede" : "Dalla sede"}</th><th scope="col">Dal</th><th scope="col">Al</th>
            <th scope="col">Richiesta il</th><th scope="col">Stato</th><th scope="col">Azioni</th>
          </tr></thead>
          <tbody>
            {righe.map((r) => (
              <tr key={r.id}>
                <th scope="row">{persona(r)}</th>
                <td>{nomeSede(direzione === "in" ? r.destination_site_id : r.origin_site_id)}</td>
                <td className="numeri">{quandoSede(r.starts_at, fuso)}</td>
                <td className="numeri">{quandoSede(r.ends_at, fuso)}</td>
                <td className="numeri">{quandoSede(r.requested_at, fuso)}</td>
                <td>{STATO_RICHIESTA[r.state]}</td>
                <td>
                  {r.state === "in_attesa" && direzione === "in" && (
                    <div className="azioni">
                      <button type="button" disabled={invio} onClick={() => { setEsito(undefined); setScelto(""); setAzione({ id: r.id, tipo: "accetta" }); }}>Accetta la richiesta dal {quandoSede(r.starts_at, fuso)}</button>
                      <button type="button" disabled={invio} onClick={() => { setEsito(undefined); setAzione({ id: r.id, tipo: "rifiuta" }); }}>Rifiuta la richiesta dal {quandoSede(r.starts_at, fuso)}</button>
                    </div>
                  )}
                  {r.state === "in_attesa" && direzione === "out" && (
                    <button type="button" disabled={invio} onClick={() => { setEsito(undefined); setAzione({ id: r.id, tipo: "ritira" }); }}>Ritira la richiesta dal {quandoSede(r.starts_at, fuso)}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {seguente && <button type="button" disabled={piu} onClick={() => void altri()}>{piu ? "Caricamento…" : "Mostra altre richieste"}</button>}
    </section>
  );
}
