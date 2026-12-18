// Una riga (prestazione) del modulo «Nuova richiesta»: prestazione dal catalogo, durata modificabile, posti di qualifica e
// attrezzature in piu, data singola o ricorrenza, finestra HH:MM sulla griglia di 15 minuti con modalita inizio/servizio.
import { useId } from "react";
import { Selezione } from "../componenti/moduli";
import { CampoR, ErroreCampo } from "./campi";
import { chiaveErrore, MAX_EXTRA, minutiDa, type BozzaRiga, type Errori } from "./modello";
import { GIORNI } from "./testi";

export interface Catalogo {
  servizi: { id: string; nome: string; durataS: number }[];
  qualifiche: { id: string; nome: string }[];
  dotazioni: { id: string; nome: string }[];
}

export default function RigaForm({ numero, riga, catalogo, errori, oggi, disabilitato, suCambio, suTogli, puoTogliere }: {
  numero: number; riga: BozzaRiga; catalogo: Catalogo; errori: Errori; oggi: string; disabilitato: boolean;
  suCambio(r: BozzaRiga): void; suTogli(): void; puoTogliere: boolean;
}) {
  const uid = useId();
  const e = (c: string) => errori[chiaveErrore(riga.k, c)];
  const imposta = <K extends keyof BozzaRiga>(c: K, v: BozzaRiga[K]) => suCambio({ ...riga, [c]: v });
  const scegliServizio = (id: string) => {
    const s = catalogo.servizi.find((x) => x.id === id);
    const min = s ? minutiDa(s.durataS) : "";
    suCambio({ ...riga, servizio: id, durata: min, durataCatalogo: min });
  };
  const giorno = (n: number, on: boolean) => imposta("giorni", on ? [...riga.giorni, n] : riga.giorni.filter((x) => x !== n));
  const attrezzatura = (id: string, on: boolean) => imposta("attrezzature", on ? [...riga.attrezzature, id] : riga.attrezzature.filter((x) => x !== id));
  const cambiaPosto = (k: number, parte: Partial<{ qualifica: string; quanti: string }>) => imposta("posti", riga.posti.map((p) => (p.k === k ? { ...p, ...parte } : p)));
  const prossimoPosto = riga.posti.reduce((m, p) => Math.max(m, p.k), 0) + 1;
  const servizio = catalogo.servizi.find((s) => s.id === riga.servizio);

  return (
    <fieldset className="sezione riga-richiesta" disabled={disabilitato}>
      <legend>Prestazione {numero}</legend>
      <Selezione
        id={`${uid}-serv`} etichetta="Prestazione" valore={riga.servizio} suCambio={scegliServizio} vuota="Scegli la prestazione"
        opzioni={catalogo.servizi.map((s) => ({ valore: s.id, testo: s.nome }))}
      />
      <ErroreCampo id={`${uid}-serv-errore`} testo={e("servizio")} />
      <CampoR
        id={`${uid}-durata`} etichetta="Durata autorizzata (minuti)" valore={riga.durata} suCambio={(v) => imposta("durata", v)} numerico errore={e("durata")}
        aiuto={servizio ? `Dal catalogo: ${minutiDa(servizio.durataS)} minuti. Puoi cambiarla solo per questa richiesta: il catalogo non cambia.` : "Si propone la durata del catalogo."}
      />

      <fieldset>
        <legend>Posti e attrezzature in più (solo per questa riga)</legend>
        <p className="aiuto">I posti e le attrezzature del catalogo ci sono già. Aggiungi solo ciò che serve in più.</p>
        {riga.posti.map((p) => (
          <div key={p.k} className="filtri">
            <Selezione id={`${uid}-q${p.k}`} etichetta="Qualifica del posto in più" valore={p.qualifica} suCambio={(v) => cambiaPosto(p.k, { qualifica: v })} vuota="Scegli la qualifica" opzioni={catalogo.qualifiche.map((q) => ({ valore: q.id, testo: q.nome }))} />
            <CampoR id={`${uid}-n${p.k}`} etichetta="Quanti posti" valore={p.quanti} suCambio={(v) => cambiaPosto(p.k, { quanti: v })} numerico />
            <div className="azioni"><button type="button" onClick={() => imposta("posti", riga.posti.filter((x) => x.k !== p.k))}>Togli il posto in più</button></div>
          </div>
        ))}
        <ErroreCampo id={`${uid}-posti-errore`} testo={e("posti")} />
        <div className="azioni sezione">
          <button type="button" disabled={riga.posti.length >= MAX_EXTRA} onClick={() => imposta("posti", [...riga.posti, { k: prossimoPosto, qualifica: "", quanti: "1" }])}>Aggiungi un posto in più</button>
        </div>
        {catalogo.dotazioni.length > 0 && (
          <fieldset>
            <legend>Attrezzature in più</legend>
            {catalogo.dotazioni.map((d) => (
              <div className="campo" key={d.id}>
                <label><input type="checkbox" checked={riga.attrezzature.includes(d.id)} disabled={!riga.attrezzature.includes(d.id) && riga.attrezzature.length >= MAX_EXTRA} onChange={(ev) => attrezzatura(d.id, ev.target.checked)} /> {d.nome}</label>
              </div>
            ))}
          </fieldset>
        )}
      </fieldset>

      <fieldset>
        <legend>Quando</legend>
        <div role="radiogroup" aria-label={`Tipo di richiesta della prestazione ${numero}`} className="campo">
          <label><input type="radio" name={`${uid}-tipo`} checked={riga.tipo === "singola"} onChange={() => imposta("tipo", "singola")} /> Una sola data</label>{" "}
          <label><input type="radio" name={`${uid}-tipo`} checked={riga.tipo === "ricorrente"} onChange={() => imposta("tipo", "ricorrente")} /> Si ripete</label>
        </div>
        {riga.tipo === "singola" ? (
          <CampoR id={`${uid}-data`} etichetta="Data" tipo="date" min={oggi} valore={riga.data} suCambio={(v) => imposta("data", v)} errore={e("data")} />
        ) : (
          <>
            <fieldset aria-describedby={`${uid}-giorni-errore`}>
              <legend>Giorni della settimana</legend>
              {GIORNI.map((g) => (
                <label key={g.n} className="giorno"><input type="checkbox" checked={riga.giorni.includes(g.n)} onChange={(ev) => giorno(g.n, ev.target.checked)} /> {g.testo}</label>
              ))}
              <ErroreCampo id={`${uid}-giorni-errore`} testo={e("giorni")} />
            </fieldset>
            <CampoR id={`${uid}-inizio`} etichetta="Prima data possibile" tipo="date" min={oggi} valore={riga.inizio} suCambio={(v) => imposta("inizio", v)} errore={e("inizio")} />
            <div role="radiogroup" aria-label={`Come finisce la ripetizione della prestazione ${numero}`} className="campo">
              <label><input type="radio" name={`${uid}-fine`} checked={riga.fineModo === "data"} onChange={() => imposta("fineModo", "data")} /> Finisce in una data</label>{" "}
              <label><input type="radio" name={`${uid}-fine`} checked={riga.fineModo === "conteggio"} onChange={() => imposta("fineModo", "conteggio")} /> Dopo un numero di occorrenze</label>
            </div>
            {riga.fineModo === "data" ? (
              <CampoR id={`${uid}-fine-data`} etichetta="Ultima data" tipo="date" min={riga.inizio || oggi} valore={riga.fine} suCambio={(v) => imposta("fine", v)} errore={e("fine")} aiuto="Al massimo 366 giorni dalla prima data." />
            ) : (
              <CampoR id={`${uid}-conta`} etichetta="Numero di occorrenze" numerico valore={riga.conteggio} suCambio={(v) => imposta("conteggio", v)} errore={e("conteggio")} aiuto="Da 1 a 200, entro 366 giorni dalla prima data." />
            )}
          </>
        )}
      </fieldset>

      <fieldset>
        <legend>Finestra oraria (ora della sede)</legend>
        <div className="filtri">
          <CampoR id={`${uid}-da`} etichetta="Dalle (HH:MM)" valore={riga.da} suCambio={(v) => imposta("da", v)} errore={e("da")} dimensione={6} aiuto="Ogni 15 minuti." />
          <CampoR id={`${uid}-a`} etichetta="Alle (HH:MM)" valore={riga.a} suCambio={(v) => imposta("a", v)} errore={e("a")} dimensione={6} aiuto="24:00 = fine giornata." />
        </div>
        <Selezione
          id={`${uid}-modo`} etichetta="La finestra vale per" valore={riga.modo} suCambio={(v) => imposta("modo", v === "servizio" ? "servizio" : "inizio")}
          opzioni={[{ valore: "inizio", testo: "L'arrivo (deve cadere nella finestra)" }, { valore: "servizio", testo: "Tutta la prestazione (deve stare nella finestra)" }]}
        />
      </fieldset>
      {puoTogliere && <div className="azioni"><button type="button" onClick={suTogli}>Togli la prestazione {numero}</button></div>}
    </fieldset>
  );
}
