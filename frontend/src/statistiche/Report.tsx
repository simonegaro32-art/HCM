// «Report» (UI-REP-06; W-REP-007, REQ-REP-007; DEC-207, DEC-208): la Direzione, a fine mese, prepara gli stessi report con pochi clic e li
// scarica. Azione primaria: «Prepara il report». Un modello ricorda le scelte, mai i numeri, e non fa niente da solo. I report pronti restano
// un'ora e li vede solo chi li ha chiesti.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { Client } from "../api/client";
import type { Prestazione } from "../cataloghi/api";
import { Campo, Messaggio, Selezione } from "../componenti/moduli";
import type { Esito } from "../operatori/api";
import { TESTO_RETE } from "../richieste/testi";
import { data, PERIODI, piuGiorni, RITMO, testoErroreStatistiche, type Lavoro, type Periodo, type Registro } from "./api";
import { cambiaModello, creaModello, FORMATI, leggiModelli, leggiReport, nomeFormato, oraFino, preparaReport, riassunto, togliModello, type Formato, type Modello, type ModelloInutile } from "./reportApi";
import Scarica from "./Scarica";
import { componi, giorniScelti, scelteDa, type Pannello, type Scelte, type Vista } from "./scelte";

const MASSIMI = 20; // come il server
interface Props {
  client: Client; tenantId: string; sessioneScaduta: () => void; registro: Registro; /** Nullo se non caricate. */ prestazioni: Prestazione[] | null; pannelli: Pannello[]; fuso: string;
  /** Le scelte della pagina Statistiche come vista, o che cosa le rende incomplete. */ daSalvare: (nome: string) => Vista | string; suTorna: () => void;
}
type Modulo = { t: "nuovo"; nome: string; formato: Formato } | { t: "cambia"; m: Modello; nome: string; formato: Formato; scelte: boolean } | { t: "prepara"; m: Modello; scelte: Scelte; manca: boolean } | { t: "elimina"; m: Modello };
const PERCHE: Record<NonNullable<Lavoro["error"]>, string> = {
  troppo_lento: "Non riuscito: servirebbe troppo tempo. Scegli un periodo più breve o meno sedi.", non_consentito: "Non riuscito: non puoi più vedere una delle sedi.", non_valido: "Non riuscito: una delle scelte non è più valida. Prepara di nuovo il report.", non_riuscito: "Non riuscito. Preparalo di nuovo.",
};
const pulito = (t: string) => t.replace(/\s+/g, " ").trim();

export default function Report({ client, tenantId, sessioneScaduta, registro, prestazioni, pannelli, fuso, daSalvare, suTorna }: Props) {
  const [modelli, setModelli] = useState<Modello[] | null>(null);
  const [inutili, setInutili] = useState<ModelloInutile[]>([]);
  const [report, setReport] = useState<Lavoro[] | null>(null);
  const [errModelli, setErrModelli] = useState<string | undefined>();
  const [errReport, setErrReport] = useState<string | undefined>();
  const [modulo, setModulo] = useState<Modulo | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [salvo, setSalvo] = useState(false);
  const titolo = useRef<HTMLHeadingElement>(null);
  const viva = useRef(true);

  const aggiorna = useCallback(async (quale: "modelli" | "report") => {
    if (quale === "modelli") {
      const r = await leggiModelli(client, tenantId);
      if (!viva.current) return;
      if (r.tipo === "scaduta") return sessioneScaduta();
      setErrModelli(r.tipo === "ok" ? undefined : r.tipo === "problema" && r.problema.stato === 403 ? testoErroreStatistiche(r.problema) : "Errore: i modelli non si sono caricati. Controlla la connessione e riprova.");
      if (r.tipo === "ok") { setModelli(r.dati.items); setInutili(r.dati.unusable ?? []); }
    } else {
      const r = await leggiReport(client, tenantId);
      if (!viva.current) return;
      if (r.tipo === "scaduta") return sessioneScaduta();
      setErrReport(r.tipo === "ok" ? undefined : r.tipo === "rete" ? "Attenzione: l'elenco dei report non si è aggiornato. Controlla la connessione e premi «Aggiorna»." : r.problema.stato === 403 ? testoErroreStatistiche(r.problema) : "Attenzione: l'elenco dei report non si è aggiornato per un problema del server. Tra poco premi «Aggiorna».");
      if (r.tipo === "ok") setReport(r.dati.items);
    }
  }, [client, tenantId, sessioneScaduta]);
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);
  useEffect(() => { void aggiorna("modelli"); void aggiorna("report"); }, [aggiorna]);
  // finché uno non è pronto si chiede a che punto è; se la rete manca ci si ferma e resta «Aggiorna»
  const aspetto = !errReport && !!report?.some((x) => x.state === "in_attesa" || x.state === "in_corso");
  useEffect(() => {
    if (!aspetto) return undefined;
    const t = setTimeout(() => void aggiorna("report"), RITMO.ms);
    return () => clearTimeout(t);
  }, [aspetto, report, aggiorna]);

  const apri = (m: Modulo | null) => { setErrore(undefined); setFatto(undefined); setModulo(m); };
  const perche = (r: Exclude<Esito<unknown>, { tipo: "ok" }>, cosa: string): string | undefined => {
    if (r.tipo === "scaduta") { sessioneScaduta(); return undefined; }
    if (r.tipo === "rete") return TESTO_RETE(cosa);
    if (r.problema.code === "troppi_modelli") return `Errore: hai già ${MASSIMI} modelli, il massimo. Eliminane uno per salvarne un altro.`;
    return r.problema.stato === 409 ? "Errore: hai già un modello con questo nome. Scegline un altro." : r.problema.stato === 403 || r.problema.code === "statistiche_occupate" ? testoErroreStatistiche(r.problema) : undefined;
  };

  async function salva(e: FormEvent) {
    e.preventDefault();
    if (salvo || (modulo?.t !== "nuovo" && modulo?.t !== "cambia")) return;
    const nome = pulito(modulo.nome);
    if (!nome) return setErrore("Errore: scrivi un nome per il modello.");
    const nuove = modulo.t === "nuovo" || modulo.scelte;
    const view = nuove ? daSalvare(nome) : { ...modulo.m.view, label: nome };
    if (typeof view === "string") return setErrore(`${view} Torna alle statistiche per correggere le scelte.`);
    const corpo = { view, panels: nuove ? pannelli.filter((p) => p.visible).map((p) => p.panel) : modulo.m.panels, format: modulo.formato };
    setSalvo(true);
    setErrore(undefined);
    const r = modulo.t === "nuovo" ? await creaModello(client, tenantId, corpo) : await cambiaModello(client, tenantId, modulo.m, corpo);
    if (!viva.current) return;
    setSalvo(false);
    if (r.tipo === "ok") { apri(null); setFatto(`Fatto: modello «${nome}» salvato.`); return void aggiorna("modelli"); }
    if (r.tipo === "problema" && (r.problema.stato === 412 || r.problema.stato === 404)) return cambiato();
    setErrore(perche(r, "Il salvataggio") ?? (r.tipo === "problema" && r.problema.stato === 422 ? "Errore: il modello non si è salvato. Usa lettere e numeri normali nel nome e riprova." : "Errore: il modello non si è salvato. Riprova tra poco."));
  }
  function cambiato() {
    apri(null);
    setModelli(null); // quelli di prima non valgono più: se la rilettura non riesce resta «Riprova»
    void aggiorna("modelli").then(() => { if (viva.current) setErrModelli((e) => e ?? "Attenzione: questo modello è cambiato o non c'è più, forse in un'altra finestra. Qui sotto vedi come sono adesso."); });
  }
  async function elimina(m: { id: string; version: number }, nome: string) {
    if (salvo) return;
    setSalvo(true);
    const r = await togliModello(client, tenantId, m);
    if (!viva.current) return;
    setSalvo(false);
    if (r.tipo === "ok") { apri(null); setFatto(`Fatto: modello «${nome}» eliminato.`); return void aggiorna("modelli"); }
    if (r.tipo === "problema" && (r.problema.stato === 412 || r.problema.stato === 404)) return cambiato();
    setErrore(perche(r, "L'eliminazione") ?? "Errore: il modello non si è eliminato. Riprova tra poco.");
  }
  async function prepara(e: FormEvent) {
    e.preventDefault();
    if (salvo || modulo?.t !== "prepara") return;
    const { m, scelte } = modulo;
    const ora = componi(scelte, registro, pannelli.map((p) => ({ ...p, visible: m.panels.includes(p.panel) })), fuso);
    if ("errore" in ora) return setErrore(ora.errore);
    setSalvo(true);
    setErrore(undefined);
    const r = await preparaReport(client, tenantId, m.view.label, ora.domanda);
    if (!viva.current) return;
    setSalvo(false);
    if (r.tipo !== "ok") return setErrore(perche(r, "La richiesta") ?? testoErroreStatistiche(r.tipo === "problema" ? r.problema : { stato: 0, code: "", campi: [] }));
    apri(null);
    setFatto(`Fatto: il report «${m.view.label}» è in preparazione. Lo trovi qui sotto appena è pronto.`);
    void aggiorna("report");
  }

  const scelteModulo = modulo?.t === "prepara" ? modulo.scelte : null;
  const giorni = scelteModulo ? giorniScelti(scelteModulo, fuso) : { da: "", a: "" };
  const metti = (parte: Partial<Scelte>) => setModulo((x) => (x?.t === "prepara" ? { ...x, scelte: { ...x.scelte, ...parte } } : x));
  const nomeIndicatore = (k: string | null | undefined) => registro.items.find((d) => d.metric_key === k)?.label;
  const attuali = daSalvare("x");
  return (
    <section>
      <h1 ref={titolo} tabIndex={-1}>Report</h1>
      <p>Prepara le statistiche da leggere o da conservare: PDF, Excel o CSV. Un modello ricorda periodo, sedi, filtri e gruppi di numeri. Non parte da solo e non manda niente a nessuno.</p>
      <div className="azioni"><button type="button" disabled={salvo} onClick={suTorna}>Torna alle statistiche</button></div>
      <Messaggio testo={fatto} tipo="ok" />

      <h2>Modelli</h2>
      <Messaggio testo={errModelli} />
      {!modelli ? (errModelli ? <button type="button" onClick={() => { setErrModelli(undefined); void aggiorna("modelli"); }}>Riprova</button> : <p role="status">Caricamento…</p>) : (
        <>
          {modelli.length + inutili.length === 0 && <p>Non hai ancora modelli. Scegli periodo, sedi e che cosa vedere nella pagina Statistiche, poi torna qui e salva quelle scelte.</p>}
          {modelli.length > 0 && (
            <ul className="voci">
              {modelli.map((m) => (
                <li key={m.id} className="voce">
                  <h3>{m.view.label}</h3>
                  <p>{riassunto(m.view, registro.sites, nomeIndicatore(m.view.metric))} {nomeFormato(m.format)}.</p>
                  <div className="azioni">
                    <button type="button" disabled={salvo} aria-label={`Prepara: ${m.view.label}`} onClick={() => apri({ t: "prepara", m, ...scelteDa(m.view, registro.sites.map((s) => s.id), prestazioni?.map((p) => p.id) ?? null) })}>Prepara</button>
                    <button type="button" disabled={salvo} aria-label={`Modifica: ${m.view.label}`} onClick={() => apri({ t: "cambia", m, nome: m.view.label, formato: m.format, scelte: false })}>Modifica</button>
                    <button type="button" disabled={salvo} aria-label={`Elimina: ${m.view.label}`} onClick={() => apri({ t: "elimina", m })}>Elimina</button>
                  </div>
                  {modulo?.t === "prepara" && modulo.m.id === m.id && (
                    <form className="modifica" onSubmit={(e) => void prepara(e)} noValidate>
                      <Selezione id="rep-periodo" etichetta="Periodo" valore={modulo.scelte.periodo} suCambio={(v) => metti({ periodo: v as Periodo, ...(v === "date" && modulo.scelte.periodo !== "date" ? { da: giorni.da, a: giorni.a } : {}) })} opzioni={PERIODI} />
                      {modulo.scelte.periodo === "date" && (
                        <>
                          <div className="campo"><label htmlFor="rep-da">Primo giorno</label><input id="rep-da" type="date" value={modulo.scelte.da} onChange={(e) => metti({ da: e.target.value })} /></div>
                          <div className="campo"><label htmlFor="rep-a">Ultimo giorno (compreso)</label><input id="rep-a" type="date" value={modulo.scelte.a} onChange={(e) => metti({ a: e.target.value })} /></div>
                        </>
                      )}
                      {modulo.scelte.periodo !== "date" && <p className="aiuto">Dal {data(giorni.da)} al {data(giorni.a)}.</p>}
                      {modulo.manca && <Messaggio testo={`Attenzione: questo modello ricordava una sede o una prestazione che non c'è più. ${m.view.site_ids && !modulo.scelte.sedi ? "Delle sue sedi non ne resta nessuna: il report si prepara per tutte le tue sedi." : "Il report si prepara senza."}`} />}
                      <Messaggio testo={errore} />
                      <div className="azioni"><button type="submit" className="primaria" disabled={salvo}>{salvo ? "Invio…" : "Prepara il report"}</button><button type="button" disabled={salvo} onClick={() => apri(null)}>Annulla</button></div>
                    </form>
                  )}
                  {modulo?.t === "cambia" && modulo.m.id === m.id && <ModuloModello modulo={modulo} suCambio={setModulo} suInvia={(e) => void salva(e)} salvo={salvo} errore={errore} suAnnulla={() => apri(null)} />}
                  {modulo?.t === "elimina" && modulo.m.id === m.id && (
                    <div className="conferma" role="group" aria-label={`Elimina il modello ${m.view.label}`}>
                      <p>Eliminare il modello «{m.view.label}»? I report già pronti restano.</p>
                      <Messaggio testo={errore} />
                      <div className="azioni"><button type="button" className="pericolo" disabled={salvo} onClick={() => void elimina(m, m.view.label)}>Elimina</button><button type="button" disabled={salvo} onClick={() => apri(null)}>Annulla</button></div>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
          {inutili.length > 0 && (
            <ul className="voci">
              {inutili.map((m) => (
                <li key={m.id} className="voce">
                  <h3>{m.label}</h3>
                  <p>Non si può più usare: ricorda numeri che il programma non ha più.</p>
                  <div className="azioni"><button type="button" disabled={salvo} aria-label={`Elimina: ${m.label}`} onClick={() => void elimina(m, m.label)}>Elimina</button></div>
                </li>
              ))}
            </ul>
          )}
          {!modulo && <Messaggio testo={errore} />}
          {modulo?.t === "nuovo" ? <ModuloModello modulo={modulo} suCambio={setModulo} suInvia={(e) => void salva(e)} salvo={salvo} errore={errore} suAnnulla={() => apri(null)} riga={typeof attuali === "string" ? undefined : riassunto(attuali, registro.sites, nomeIndicatore(attuali.metric))} />
            : modelli.length + inutili.length >= MASSIMI ? <p>Hai {MASSIMI} modelli, il massimo. Eliminane uno per salvarne un altro.</p>
              : <div className="azioni"><button type="button" disabled={salvo} onClick={() => apri({ t: "nuovo", nome: "", formato: "pdf" })}>Salva un modello</button></div>}
        </>
      )}

      <h2>Report pronti</h2>
      <p>Restano qui per un'ora, poi si cancellano. Li vedi solo tu.</p>
      <Messaggio testo={errReport} />
      {(errReport || !report) && <button type="button" onClick={() => void aggiorna("report")}>Aggiorna</button>}
      {report?.length === 0 && <p>Nessun report nell'ultima ora.</p>}
      {report && report.length > 0 && (
        <ul className="voci">
          {report.map((x) => (
            <li key={x.query_id} className="voce">
              <h3>{x.label}</h3>
              <p>Dal {data(x.period_start)} al {data(piuGiorni(x.period_end, -1))}. {x.state === "fallito" ? PERCHE[x.error ?? "non_riuscito"] : x.state === "pronto" ? `Pronto, si può scaricare fino alle ${oraFino(x.available_until, fuso)}.` : x.state === "in_corso" ? "In preparazione…" : "In attesa di essere preparato…"}</p>
              {x.state === "pronto" && <Scarica client={client} tenantId={tenantId} sessioneScaduta={sessioneScaduta} calcolo={{ id: x.query_id, da: x.period_start, dopo: x.period_end }} primo={modelli?.find((m) => m.view.label === x.label)?.format} nome={`${x.label ?? ""}, dal ${data(x.period_start)}`} />}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function ModuloModello({ modulo, suCambio, suInvia, salvo, errore, suAnnulla, riga }: {
  modulo: Extract<Modulo, { t: "nuovo" | "cambia" }>; suCambio: (m: Modulo) => void; suInvia: (e: FormEvent) => void; salvo: boolean; errore: string | undefined; suAnnulla: () => void; /** Le scelte che si salverebbero. */ riga?: string | undefined;
}) {
  return (
    <form className={modulo.t === "nuovo" ? "modulo" : "modifica"} onSubmit={suInvia} noValidate>
      {riga && <p>Scelte della pagina Statistiche: {riga.charAt(0).toLowerCase() + riga.slice(1)}</p>}
      <Campo id="rep-nome" etichetta="Nome del modello" valore={modulo.nome} suCambio={(nome) => suCambio({ ...modulo, nome: nome.slice(0, 60) })} aiuto="È anche il titolo del report." />
      <Selezione id="rep-formato" etichetta="Formato" valore={modulo.formato} suCambio={(v) => suCambio({ ...modulo, formato: v as Formato })} opzioni={FORMATI} aiuto="Quando è pronto puoi scaricare anche gli altri." />
      {modulo.t === "cambia" && <label className="opzione"><input type="checkbox" checked={modulo.scelte} onChange={(e) => suCambio({ ...modulo, scelte: e.target.checked })} /> Usa le scelte che ci sono adesso nella pagina Statistiche</label>}
      <Messaggio testo={errore} />
      <div className="azioni"><button type="submit" className="primaria" disabled={salvo}>{salvo ? "Salvataggio…" : "Salva modello"}</button><button type="button" disabled={salvo} onClick={suAnnulla}>Annulla</button></div>
    </form>
  );
}
