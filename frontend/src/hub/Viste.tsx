// Viste salvate della pagina Visite (W-HUB-015, UI-PLN-06): personali, della sede. Aprirne una cambia solo cio che si vede,
// mai una visita. Le date relative («questa settimana») si ricalcolano ogni volta.
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { CampoR } from "../richieste/campi";
import { dataIt } from "../richieste/testi";
import { creaVista, eliminaVista, salvaVista, type Vista } from "./api";
import type { ContestoHub } from "./contesto";
import { corpoVista, scartoDi, testoScarto, type Impostazioni } from "./vista";

const NOME_MASSIMO = 60; // come il server
const COPIA = " (copia)";
type Modulo = { t: "nuova" | "rinomina" | "duplica"; nome: string } | { t: "elimina" };

export default function Viste({ ctx, imp, viste, scelta, suViste, suScelta, suSalvata, suRipristina }: {
  ctx: ContestoHub; imp: Impostazioni; viste: Vista[]; scelta: string;
  suViste(v: Vista[]): void; /** Apre la vista (o nessuna, con ""). */ suScelta(id: string): void; /** Vista scritta sul server; con `applica` si mostra, altrimenti resta a video cio che c'e. */ suSalvata(v: Vista, applica: boolean): void; suRipristina(): void;
}) {
  const uid = useId();
  const [modulo, setModulo] = useState<Modulo | null>(null);
  const [relativa, setRelativa] = useState(true);
  const [errore, setErrore] = useState<string | undefined>();
  const [errNome, setErrNome] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const v = viste.find((x) => x.id === scelta);
  const adesso = Date.now();
  const scarto = scartoDi(imp, adesso, ctx.fuso);
  const metti = (n: Vista) => suViste([...viste.filter((x) => x.id !== n.id).map((x) => (n.is_default ? { ...x, is_default: false } : x)), n].sort((a, b) => a.label.localeCompare(b.label, "it")));
  const pulisci = () => { setErrore(undefined); setErrNome(undefined); setFatto(undefined); };
  const apri = (m: Modulo) => { pulisci(); setRelativa(true); setModulo(m); setTimeout(() => document.getElementById(`${uid}-${m.t === "elimina" ? "si" : "nome"}`)?.focus(), 0); };

  async function scrivi(chiamata: ReturnType<typeof creaVista>, testo: (n: Vista) => string, applica = false) {
    setInvio(true);
    const e = await chiamata;
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") {
      if (e.tipo === "problema" && e.problema.code === "vista_nome_usato") return setErrNome("Hai già una vista con questo nome. Scegline un altro.");
      return setErrore(ctx.fallimento(e, "Il salvataggio della vista"));
    }
    metti(e.dati);
    suSalvata(e.dati, applica);
    setModulo(null);
    setFatto(testo(e.dati));
  }
  function conferma() {
    if (!modulo || invio) return;
    pulisci();
    if (modulo.t === "elimina") return void elimina();
    const nome = modulo.nome.trim();
    if (!nome) return setErrNome("Scrivi un nome per la vista.");
    if (modulo.t === "nuova") return void scrivi(creaVista(ctx, corpoVista(imp, nome, false, relativa, adesso, ctx.fuso)), (n) => `Fatto: vista «${n.label}» salvata.`);
    if (!v) return;
    const parte = { filters: v.filters, columns: v.columns, sort: v.sort, label: nome };
    if (modulo.t === "duplica") return void scrivi(creaVista(ctx, { ...parte, is_default: false }), (n) => `Fatto: copia «${n.label}» creata.`, true);
    return void scrivi(salvaVista(ctx, v.id, v.version, { ...parte, is_default: v.is_default }), (n) => `Fatto: ora la vista si chiama «${n.label}».`);
  }
  async function elimina() {
    if (!v) return;
    setInvio(true);
    const e = await eliminaVista(ctx, v.id);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok" && !(e.tipo === "problema" && e.problema.stato === 404)) return setErrore(ctx.fallimento(e, "L'eliminazione della vista"));
    suViste(viste.filter((x) => x.id !== v.id));
    suScelta("");
    setModulo(null);
    setFatto(`Fatto: vista «${v.label}» eliminata. Nessuna visita è cambiata.`);
  }

  return (
    <section className="sezione" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`}>Viste salvate</h3>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errore} />
      <fieldset className="filtri" disabled={invio}>
        <legend>Scegliere o salvare una vista</legend>
        <Selezione id={`${uid}-v`} etichetta="Vista" valore={scelta} vuota={viste.length ? "Nessuna vista scelta" : "Non hai ancora viste salvate"} suCambio={(id) => { pulisci(); setModulo(null); suScelta(id); }} opzioni={viste.map((x) => ({ valore: x.id, testo: `${x.label}${x.is_default ? " (si apre da sola)" : ""}` }))} />
        <div className="azioni">
          <button type="button" onClick={() => apri({ t: "nuova", nome: "" })}>Salva come nuova vista</button>
          {v && <>
            <button type="button" onClick={() => { pulisci(); void scrivi(salvaVista(ctx, v.id, v.version, corpoVista(imp, v.label, v.is_default, !v.filters.fixed_date, adesso, ctx.fuso)), (n) => `Fatto: vista «${n.label}» aggiornata con quello che vedi.`); }}>Aggiorna questa vista</button>
            <button type="button" onClick={() => apri({ t: "rinomina", nome: v.label })}>Rinomina</button>
            <button type="button" onClick={() => apri({ t: "duplica", nome: `${v.label.slice(0, NOME_MASSIMO - COPIA.length)}${COPIA}` })}>Duplica</button>
            <button type="button" onClick={() => { pulisci(); void scrivi(salvaVista(ctx, v.id, v.version, { label: v.label, filters: v.filters, columns: v.columns, sort: v.sort, is_default: !v.is_default }), (n) => (n.is_default ? `Fatto: «${n.label}» si aprirà da sola in questa pagina.` : `Fatto: «${n.label}» non si apre più da sola.`)); }}>{v.is_default ? "Non aprirla più da sola" : "Aprila sempre all'inizio"}</button>
            <button type="button" onClick={() => apri({ t: "elimina" })}>Elimina</button>
          </>}
          <button type="button" onClick={() => { pulisci(); setModulo(null); suRipristina(); }}>Torna alla vista normale</button>
        </div>
      </fieldset>
      {modulo && (
        <form className={modulo.t === "elimina" ? "conferma" : "modulo"} noValidate aria-label={modulo.t === "elimina" ? "Conferma dell'eliminazione" : "Dati della vista"} onSubmit={(e) => { e.preventDefault(); conferma(); }}>
          {modulo.t === "elimina" ? <p>Eliminare la vista «{v?.label}»? Si elimina solo la vista: le visite non cambiano.</p> : (
            <fieldset disabled={invio}>
              <legend>{modulo.t === "nuova" ? "Nuova vista con date, filtri, colonne e ordine che vedi" : modulo.t === "duplica" ? "Copia della vista" : "Nuovo nome della vista"}</legend>
              <CampoR id={`${uid}-nome`} etichetta="Nome della vista" valore={modulo.nome} errore={errNome} suCambio={(nome) => { setErrNome(undefined); setModulo({ ...modulo, nome: nome.slice(0, NOME_MASSIMO) }); }} aiuto="La vedi solo tu. Non scrivere nomi di pazienti." />
              {modulo.t === "nuova" && scarto !== null && (
                <>
                  <label className="opzione"><input type="radio" name={`${uid}-d`} checked={relativa} onChange={() => setRelativa(true)} />Mostra sempre {testoScarto(imp.layout, scarto)}</label>
                  <label className="opzione"><input type="radio" name={`${uid}-d`} checked={!relativa} onChange={() => setRelativa(false)} />Mostra sempre {imp.layout === "giorno" ? "il" : "la settimana del"} {dataIt(imp.data)}</label>
                </>
              )}
              {modulo.t === "nuova" && scarto === null && <p>La vista resterà ferma {imp.layout === "giorno" ? "al" : "alla settimana del"} {dataIt(imp.data)}.</p>}
            </fieldset>
          )}
          <div className="azioni">
            <button id={`${uid}-si`} type="submit" className={modulo.t === "elimina" ? "pericolo" : "primaria"} disabled={invio}>{modulo.t === "elimina" ? "Elimina la vista" : modulo.t === "duplica" ? "Crea la copia" : modulo.t === "nuova" ? "Salva la vista" : "Salva il nome"}</button>
            <button type="button" disabled={invio} onClick={() => { pulisci(); setModulo(null); }}>Annulla</button>
          </div>
        </form>
      )}
    </section>
  );
}
