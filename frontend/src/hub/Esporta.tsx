// «Esporta» (UI-VIS-13; W-HUB-013, REQ-HUB-013, GX-HUB-013; DEC-209…211): chi lavora in ufficio porta fuori un elenco della sede per una
// riunione, una telefonata o un controllo. Azione primaria: «Scarica il file». Si sceglie solo fra cio che si puo gia leggere; il file non
// resta sul server e non si manda a nessuno. Un modello ricorda le scelte, mai le righe, e vale in ogni sede di chi l'ha salvato.
import { NOMI } from "../testi/parole";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { salvaFile } from "../api/salvaFile";
import type { Client } from "../api/client";
import { elencoPrestazioni, elencoVoci } from "../cataloghi/api";
import { Campo, Messaggio, Selezione } from "../componenti/moduli";
import { leggiNomi, type Nomi } from "../conflitti/api";
import { CampoR } from "../richieste/campi";
import { PRIORITA } from "../richieste/testi";
import { data } from "../statistiche/api";
import { FORMATI, type Formato } from "../statistiche/reportApi";
import { oggiSede } from "../veicoli/calendario";
import { useSede } from "../contesto/sede";
import { useHub, type Fallito } from "./contesto";
import {
  cambiaModello, chiediFile, corpoModello, creaModello, giorniScelti, leggiElenchi, leggiModelli, manca, metti, nomeFile, nonViste, partenza, PERIODI, riassunto, richiesta, scelteDa, sposta, testoErroreFile, togliModello,
  type Elenchi, type Filtro, type Modello, type ModelloInutile, type Periodo, type Scelte,
} from "./esportaApi";
import { ESECUZIONE, EVENTI } from "./testi";

const MASSIMI = 20; // come il server
type Voci = { valore: string; testo: string }[];
const ordinate = (o: Record<string, string>): Voci => Object.entries(o).map(([valore, testo]) => ({ valore, testo })).sort((x, y) => x.testo.localeCompare(y.testo, "it"));
const STATI_VISITA: Voci = [...(["da_eseguire", "arrivata", "in_corso", "completata", "interrotta", "non_eseguita"] as const).map((v) => ({ valore: v, testo: ESECUZIONE[v].replace(" (!)", "") })), { valore: "annullata", testo: "Annullata" }];
const NOMI_FILTRI: Record<Filtro, { etichetta: string; vuota: string }> = {
  visit_state: { etichetta: "Stato della visita", vuota: "Tutti" }, priority: { etichetta: "Priorità", vuota: "Tutte" }, service_id: { etichetta: "Prestazione", vuota: "Tutte" }, operator_id: { etichetta: "Operatore", vuota: "Tutti" },
  vehicle_id: { etichetta: "Veicolo", vuota: "Tutti" }, status: { etichetta: "Stato", vuota: "Tutti" }, qualification_id: { etichetta: "Qualifica", vuota: "Tutte" }, event_type: { etichetta: "Che cosa", vuota: "Tutto" }, channel: { etichetta: "Dove", vuota: "Canale di sede e annunci" },
};

export default function Esporta({ client }: { client: Client }) {
  const ctx = useHub(client);
  const { tenantId, siteId, fuso } = ctx;
  const { sede } = useSede();
  const uid = useId();
  const [elenchi, setElenchi] = useState<Elenchi | null>(null);
  const [s, setS] = useState<Scelte | null>(null);
  const [modelli, setModelli] = useState<Modello[] | null>(null);
  const [inutili, setInutili] = useState<ModelloInutile[]>([]);
  const [nomi, setNomi] = useState<Nomi>({ operatori: {}, veicoli: {} });
  const [cataloghi, setCataloghi] = useState<{ prestazioni: Voci | null; qualifiche: Voci | null }>({ prestazioni: null, qualifiche: null });
  const [errElenchi, setErrElenchi] = useState<string | undefined>();
  const [errModelli, setErrModelli] = useState<string | undefined>();
  const [errNomi, setErrNomi] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [errModello, setErrModello] = useState<string | undefined>();
  const [nota, setNota] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [fattoModello, setFattoModello] = useState<string | undefined>();
  const [usato, setUsato] = useState<Modello | null>(null);
  const [nome, setNome] = useState<string | null>(null); // il modulo «Salva come modello» e aperto
  const [elimino, setElimino] = useState<string | null>(null);
  const [preparo, setPreparo] = useState(false);
  const [salvo, setSalvo] = useState(false);
  const [giro, setGiro] = useState(0);
  const viva = useRef(true);
  const scelteRef = useRef<HTMLHeadingElement>(null);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;

  const rileggiModelli = useCallback(async (signal?: AbortSignal) => {
    const r = await leggiModelli(ctxRef.current, signal);
    if (!viva.current) return;
    if (r.tipo === "ok") { setModelli(r.dati.items); setInutili(r.dati.unusable); setErrModelli(undefined); }
    else setErrModelli(ctxRef.current.fallimento(r, "La lettura dei modelli"));
  }, []);
  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    const poi = () => undefined; // lettura interrotta uscendo dalla pagina
    void leggiElenchi(ctxRef.current, c.signal).then((r) => {
      if (c.signal.aborted) return;
      if (r.tipo !== "ok") return setErrElenchi(ctxRef.current.fallimento(r, "La lettura degli elenchi"));
      setElenchi(r.dati);
      const primo = r.dati.items[0];
      setS((x) => x ?? (primo ? partenza(primo) : null));
    }, poi);
    void rileggiModelli(c.signal).catch(poi);
    void leggiNomi(client, tenantId, siteId, c.signal).then((n) => { if (!c.signal.aborted) setNomi(n); }, poi);
    void Promise.all([elencoPrestazioni(client, tenantId, c.signal), elencoVoci(client, tenantId, "qualifiche", c.signal)]).then(([p, q]) => {
      if (c.signal.aborted) return;
      setErrNomi(p.tipo !== "ok" || q.tipo !== "ok");
      setCataloghi({ prestazioni: p.tipo === "ok" ? p.dati.map((x) => ({ valore: x.id, testo: x.name })) : null, qualifiche: q.tipo === "ok" ? q.dati.map((x) => ({ valore: x.id, testo: x.label })) : null });
    }, poi);
    return () => { viva.current = false; c.abort(); };
  }, [client, tenantId, siteId, rileggiModelli, giro]);

  const elenco = elenchi?.items.find((e) => e.dataset === s?.elenco);
  const oggi = () => oggiSede(Date.now(), fuso);
  const pulisci = () => { setErrore(undefined); setErrModello(undefined); setNota(undefined); setFatto(undefined); setFattoModello(undefined); setElimino(null); };
  const cambia = (parte: Partial<Scelte>) => { if (preparo) return; setErrore(undefined); setFatto(undefined); setS((x) => x && { ...x, ...parte }); };
  const filtra = (f: Filtro, v: string) => { setErrore(undefined); setFatto(undefined); setS((x) => x && { ...x, filtri: { ...x.filtri, [f]: v } }); };
  const opzioni = (f: Filtro): Voci => {
    const voci: Voci = f === "visit_state" ? STATI_VISITA : f === "priority" ? PRIORITA : f === "status" ? [{ valore: "attivo", testo: "Attivo" }, { valore: "non_attivo", testo: "Non attivo" }]
      : f === "service_id" ? cataloghi.prestazioni ?? [] : f === "qualification_id" ? cataloghi.qualifiche ?? [] : f === "operator_id" ? ordinate(nomi.operatori) : f === "vehicle_id" ? ordinate(nomi.veicoli)
        : f === "event_type" ? Object.entries(EVENTI).map(([valore, testo]) => ({ valore, testo })) : [{ valore: "sede", testo: "Solo canale di sede" }, { valore: "annuncio", testo: "Solo annunci" }];
    const scelto = s?.filtri[f];
    return scelto && !voci.some((v) => v.valore === scelto) ? [...voci, { valore: scelto, testo: "Scelta del modello, nome non disponibile" }] : voci; // un filtro attivo si vede sempre
  };

  async function scarica(e: FormEvent) {
    e.preventDefault();
    if (preparo || !s || !elenco || !elenchi) return;
    const g = oggi();
    setFatto(undefined);
    const perche = manca(s, elenco, elenchi, g);
    setErrore(perche);
    if (perche) return;
    setPreparo(true);
    const r = await chiediFile(ctxRef.current, richiesta(s, elenco, g));
    if (!viva.current) return; // cambiata sede o pagina: quel file non serve piu
    setPreparo(false);
    if (r.tipo !== "ok") return setErrore(ctxRef.current.fallimento(r, "La preparazione del file", (p) => testoErroreFile(p, elenco)));
    salvaFile(r.dati, nomeFile(s, elenco, g, sede.code));
    setFatto("Fatto: il file è pronto e il browser lo sta scaricando. Cancellalo quando non ti serve più.");
  }

  function usa(m: Modello) {
    pulisci();
    setNome(null);
    const e = elenchi?.items.find((x) => x.dataset === m.dataset);
    if (!e) return;
    const { scelte, tolte } = scelteDa(m, e);
    setS(scelte);
    setUsato(m);
    if (tolte) setNota(tolte === 1 ? "Attenzione: il modello aveva una colonna che non puoi vedere. Il file si prepara senza; nel modello resta." : `Attenzione: il modello aveva ${tolte} colonne che non puoi vedere. Il file si prepara senza; nel modello restano.`);
    scelteRef.current?.focus();
  }
  function nonRiuscito(r: Fallito, azione: string) {
    if (r.tipo === "problema" && r.problema.code === "troppi_modelli") return `Errore: hai già ${MASSIMI} modelli, il massimo. Eliminane uno per salvarne un altro.`;
    if (r.tipo === "problema" && r.problema.stato === 409 && r.problema.code !== "contesto_sede_diverso") return "Errore: hai già un modello con questo nome. Scegline un altro.";
    return ctxRef.current.fallimento(r, azione);
  }
  const cambiato = (r: Fallito) => r.tipo === "problema" && (r.problema.stato === 412 || (r.problema.stato === 404 && r.problema.code !== "sede_non_disponibile"));
  async function ricarica() {
    setUsato(null);
    setNome(null);
    setElimino(null);
    setModelli(null);
    await rileggiModelli();
    if (viva.current) setErrModelli((x) => x ?? "Attenzione: il modello è cambiato o non c'è più, forse in un'altra finestra. Qui vedi come sono adesso.");
  }
  async function salva(e: FormEvent | null, sopra?: Modello) {
    e?.preventDefault();
    if (salvo || !s || !elenco || !elenchi) return;
    const label = (sopra?.label ?? nome ?? "").replace(/\s+/g, " ").trim();
    setFattoModello(undefined);
    const perche = !label ? "Errore: scrivi un nome per il modello." : manca(sopra ? { ...s, colonne: [...s.colonne, ...nonViste(sopra, elenco)] } : s, elenco, elenchi, null);
    setErrModello(perche);
    if (perche) return;
    setSalvo(true);
    const corpo = corpoModello(s, elenco, label, sopra);
    const r = sopra ? await cambiaModello(ctxRef.current, sopra, corpo) : await creaModello(ctxRef.current, corpo);
    if (!viva.current) return;
    setSalvo(false);
    if (r.tipo !== "ok") return cambiato(r) ? void ricarica() : setErrModello(nonRiuscito(r, "Il salvataggio"));
    setNome(null);
    setUsato(r.dati);
    setFattoModello(`Fatto: modello «${label}» salvato${[s.filtri.operator_id, s.filtri.vehicle_id, elenco.needs_period && s.periodo === "date"].some(Boolean) ? ", senza operatore, veicolo e date precise: si scelgono ogni volta" : ""}.`);
    void rileggiModelli();
  }
  async function elimina(m: { id: string; version: number; label: string }) {
    if (salvo) return;
    setSalvo(true);
    setErrModelli(undefined);
    const r = await togliModello(ctxRef.current, m);
    if (!viva.current) return;
    setSalvo(false);
    if (r.tipo !== "ok") return cambiato(r) ? void ricarica() : setErrModelli(nonRiuscito(r, "L'eliminazione"));
    setElimino(null);
    if (usato?.id === m.id) setUsato(null);
    setFattoModello(`Fatto: modello «${m.label}» eliminato.`);
    void rileggiModelli();
  }

  const g = s ? giorniScelti(s, oggi()) : { da: "", a: "" };
  const pieno = (modelli?.length ?? 0) + inutili.length >= MASSIMI;
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`}>{NOMI.esporta}</h2>
      <p>Scarica un elenco di questa sede in PDF, Excel o CSV. Trovi solo quello che puoi già vedere nell'hub. Il file non resta sul server e non viene mandato a nessuno: da quando lo scarichi, custodirlo spetta a te.</p>
      <Messaggio testo={errElenchi} />
      {errElenchi && <button type="button" onClick={() => { setErrElenchi(undefined); setErrModelli(undefined); setGiro((x) => x + 1); }}>Riprova</button>}
      {!elenchi && !errElenchi && <p role="status">Caricamento…</p>}
      {elenchi && !elenco && <p>Il tuo accesso non consente di esportare elenchi di questa sede.</p>}
      {elenchi && elenco && s && (
        <>
          <h3>I tuoi modelli</h3>
          <Messaggio testo={errModelli} />
          <Messaggio testo={fattoModello} tipo="ok" />
          {!modelli && (errModelli ? <button type="button" onClick={() => { setErrModelli(undefined); void rileggiModelli(); }}>Ricarica i modelli</button> : <p role="status">Caricamento dei modelli…</p>)}
          {modelli && modelli.length + inutili.length === 0 && <p>Non ne hai ancora. Fai le tue scelte qui sotto e salvale: la prossima volta le ritrovi, in ogni tua sede.</p>}
          {modelli && modelli.length + inutili.length > 0 && (
            <ul className="voci">
              {[...modelli.map((x) => ({ m: x, pieno: x })), ...inutili.map((x) => ({ m: x, pieno: undefined }))].map(({ m, pieno: p }) => {
                const e = p && elenchi.items.find((x) => x.dataset === p.dataset);
                return (
                  <li key={m.id} className="voce">
                    <h4>{m.label}</h4>
                    <p>{p ? (e ? riassunto(p, e) : "In questa sede non puoi esportare questo elenco.") : "Non si può più usare: ricorda scelte che il programma non ha più."}</p>
                    <div className="azioni">
                      {p && e && <button type="button" disabled={salvo || preparo} aria-label={`Usa: ${m.label}`} onClick={() => usa(p)}>Usa</button>}
                      <button type="button" disabled={salvo} aria-label={`Elimina: ${m.label}`} onClick={() => { pulisci(); setElimino(m.id); }}>Elimina</button>
                    </div>
                    {elimino === m.id && (
                      <div className="conferma" role="group" aria-label={`Elimina il modello ${m.label}`}>
                        <p>Eliminare il modello «{m.label}»? I file già scaricati restano dove sono.</p>
                        <div className="azioni"><button type="button" className="pericolo" disabled={salvo} onClick={() => void elimina(m)}>Elimina modello</button><button type="button" disabled={salvo} onClick={() => setElimino(null)}>Annulla</button></div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <h3 ref={scelteRef} tabIndex={-1}>{usato ? `Che cosa esportare, dal modello «${usato.label}»` : "Che cosa esportare"}</h3>
          <Messaggio testo={nota} />
          <form className="esporta" aria-label="Esportazione" noValidate onSubmit={(e) => void scarica(e)}>
            <fieldset className="filtri dall-alto" disabled={preparo}>
              <legend>Elenco{elenco.needs_period ? " e periodo" : ""}</legend>
              <Selezione id={`${uid}-el`} etichetta="Elenco" valore={s.elenco} suCambio={(v) => { pulisci(); setUsato(null); setS(partenza(elenchi.items.find((x) => x.dataset === v)!, s.formato)); }} opzioni={elenchi.items.map((x) => ({ valore: x.dataset, testo: x.label }))} />
              {elenco.needs_period && <Selezione id={`${uid}-pe`} etichetta="Periodo" valore={s.periodo} suCambio={(v) => cambia({ periodo: v as Periodo, ...(v === "date" && s.periodo !== "date" ? { da: g.da, a: g.a } : {}) })} opzioni={PERIODI} {...(s.periodo === "date" ? {} : { aiuto: g.da === g.a ? `Il ${data(g.da)}.` : `Dal ${data(g.da)} al ${data(g.a)}.` })} />}
              {elenco.needs_period && s.periodo === "date" && (
                <>
                  <CampoR id={`${uid}-da`} etichetta="Primo giorno" tipo="date" valore={s.da} suCambio={(v) => cambia({ da: v })} />
                  <CampoR id={`${uid}-a`} etichetta="Ultimo giorno (compreso)" tipo="date" valore={s.a} suCambio={(v) => cambia({ a: v })} />
                </>
              )}
            </fieldset>
            {elenco.note && <p>{elenco.note}</p>}
            {elenco.filters.length > 0 && (
              <fieldset className="filtri dall-alto" disabled={preparo}>
                <legend>Filtri</legend>
                {elenco.filters.map((f) => <Selezione key={f} id={`${uid}-${f}`} etichetta={NOMI_FILTRI[f].etichetta} vuota={NOMI_FILTRI[f].vuota} valore={s.filtri[f] ?? ""} suCambio={(v) => filtra(f, v)} opzioni={opzioni(f)} />)}
              </fieldset>
            )}
            {errNomi && elenco.filters.some((f) => f === "service_id" || f === "qualification_id") && <Messaggio testo="Attenzione: prestazioni e qualifiche non si sono caricate e qui non si possono scegliere. Ricarica la pagina per riprovare." />}
            <fieldset className="colonne" disabled={preparo}>
              <legend>Colonne</legend>
              {elenco.columns.map((c) => (
                <label key={c.key} className="opzione"><input type="checkbox" checked={s.colonne.includes(c.key)} onChange={(e) => cambia({ colonne: metti(s.colonne, c.key, e.target.checked, elenco) })} /> {c.label}</label>
              ))}
            </fieldset>
            {s.colonne.length > 1 && (
              <details className="ordine">
                <summary>Cambia l'ordine delle colonne</summary>
                <ol className="disponi">
                  {s.colonne.map((k, i) => {
                    const c = elenco.columns.find((x) => x.key === k)!;
                    return (
                      <li key={k}>
                        <span className="opzione">{c.label}</span>
                        <button type="button" disabled={i === 0} aria-label={`Sposta su ${c.label}`} onClick={() => cambia({ colonne: sposta(s.colonne, i, -1) })}>Sposta su</button>
                        <button type="button" disabled={i === s.colonne.length - 1} aria-label={`Sposta giù ${c.label}`} onClick={() => cambia({ colonne: sposta(s.colonne, i, 1) })}>Sposta giù</button>
                      </li>
                    );
                  })}
                </ol>
              </details>
            )}
            <Selezione id={`${uid}-fo`} etichetta="Formato" valore={s.formato} suCambio={(v) => cambia({ formato: v as Formato })} opzioni={FORMATI} aiuto={`PDF per leggere e stampare, fino a ${elenchi.max_pdf_columns} colonne. Excel per lavorarci. CSV per altri programmi: ha solo le righe, senza filtri né avvisi, e se lo apri con Excel CAP e telefoni possono perdere gli zeri davanti.`} />
            <Messaggio testo={errore} />
            <Messaggio testo={fatto} tipo="ok" />
            <div className="azioni">
              <button type="submit" className="primaria" disabled={preparo}>{preparo ? "Preparazione del file…" : "Scarica il file"}</button>
              {modelli && usato && <button type="button" disabled={salvo} onClick={() => void salva(null, usato)}>Aggiorna il modello «{usato.label}»</button>}
              {modelli && nome === null && !pieno && <button type="button" disabled={salvo} onClick={() => { setErrModello(undefined); setNome(""); }}>Salva come nuovo modello</button>}
            </div>
          </form>
          {pieno && <p>Hai {MASSIMI} modelli, il massimo. Eliminane uno per salvarne un altro.</p>}
          {nome !== null && (
            <form className="modulo" aria-label="Nuovo modello" noValidate onSubmit={(e) => void salva(e)}>
              <Campo id={`${uid}-no`} etichetta="Nome del modello" valore={nome} suCambio={(v) => setNome(v.slice(0, 60))} aiuto="Ricorda elenco, periodo, filtri, colonne e formato. Operatore, veicolo e date precise si scelgono ogni volta." />
              <Messaggio testo={errModello} />
              <div className="azioni"><button type="submit" className="primaria" disabled={salvo}>{salvo ? "Salvataggio…" : "Salva modello"}</button><button type="button" disabled={salvo} onClick={() => { setNome(null); setErrModello(undefined); }}>Annulla</button></div>
            </form>
          )}
          {nome === null && <Messaggio testo={errModello} />}
        </>
      )}
    </section>
  );
}
