// Viste salvate delle statistiche (W-REP-006, DEC-204): le scelte della pagina con un nome, personali. Aprirne una mette le scelte nel
// modulo e basta: i numeri si chiedono sempre con «Calcola».
import { useState } from "react";
import { Campo, Messaggio, Selezione } from "../componenti/moduli";
import type { Vista } from "./scelte";

const MASSIME = 10; // come il server
type Modulo = { t: "salva"; nome: string; predefinita: boolean } | { t: "elimina" };

export default function Viste({ viste, scelta, salvo, suApri, suSalva, daSalvare }: {
  viste: Vista[]; scelta: string; salvo: boolean; suApri: (nome: string) => void;
  /** Scrive tutte le viste; `aperta` è quella che resta scelta. Vero se è andata. */ suSalva: (v: Vista[], aperta: string, fatto: string) => Promise<boolean>;
  /** Le scelte di adesso come vista, o che cosa le rende incomplete. */ daSalvare: (nome: string, predefinita: boolean) => Vista | string;
}) {
  const [modulo, setModulo] = useState<Modulo | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const aperta = viste.find((v) => v.label === scelta);
  const uguale = (a: string, b: string) => a.toLocaleLowerCase("it") === b.toLocaleLowerCase("it");

  async function salva() {
    if (modulo?.t !== "salva" || salvo) return;
    const nome = modulo.nome.replace(/\s+/g, " ").trim();
    if (!nome) return setErrore("Errore: scrivi un nome per la vista.");
    const stessa = viste.find((v) => uguale(v.label, nome));
    if (stessa && stessa !== aperta) return setErrore("Errore: hai già una vista con questo nome. Scegline un altro, oppure apri quella vista per cambiarla.");
    if (!stessa && viste.length >= MASSIME) return setErrore(`Errore: puoi salvare al massimo ${MASSIME} viste. Eliminane una.`);
    const nuova = daSalvare(nome, modulo.predefinita);
    if (typeof nuova === "string") return setErrore(nuova);
    const altre = nuova.is_default ? viste.map((v) => ({ ...v, is_default: false })) : viste;
    const tutte = stessa ? altre.map((v) => (v.label === stessa.label ? nuova : v)) : [...altre, nuova];
    if (await suSalva(tutte, nome, stessa ? `Fatto: vista «${nome}» aggiornata.` : `Fatto: vista «${nome}» salvata.`)) setModulo(null);
  }
  const apri = (m: Modulo) => { setErrore(undefined); setModulo(m); };
  return (
    <div className="sezione">
      <div className="filtri">
        {viste.length > 0 && <Selezione id="stat-vista" etichetta="Viste salvate" valore={aperta ? scelta : ""} suCambio={(v) => { setModulo(null); suApri(v); }} vuota="Nessuna" opzioni={viste.map((v) => ({ valore: v.label, testo: v.is_default ? `${v.label} (si apre da sola)` : v.label }))} />}
        <div className="azioni">
          <button type="button" aria-expanded={modulo?.t === "salva"} disabled={salvo} onClick={() => apri({ t: "salva", nome: aperta?.label ?? "", predefinita: aperta?.is_default ?? false })}>Salva questa vista</button>
          {aperta && <button type="button" disabled={salvo} onClick={() => apri({ t: "elimina" })}>Elimina vista</button>}
        </div>
      </div>
      {modulo?.t === "salva" && (
        <form className="modulo" onSubmit={(e) => { e.preventDefault(); void salva(); }} noValidate>
          <Campo id="stat-vista-nome" etichetta="Nome della vista" valore={modulo.nome} suCambio={(nome) => setModulo({ ...modulo, nome: nome.slice(0, 60) })} aiuto="Ricorda periodo, sedi, filtri e confronto, non i numeri. Con lo stesso nome della vista aperta la sostituisce." />
          <label className="opzione"><input type="checkbox" checked={modulo.predefinita} onChange={(e) => setModulo({ ...modulo, predefinita: e.target.checked })} /> Apri le statistiche con questa vista</label>
          <Messaggio testo={errore} />
          <div className="azioni"><button type="submit" className="primaria" disabled={salvo}>{salvo ? "Salvataggio…" : "Salva vista"}</button><button type="button" disabled={salvo} onClick={() => setModulo(null)}>Annulla</button></div>
        </form>
      )}
      {modulo?.t === "elimina" && aperta && (
        <div className="conferma" role="group" aria-label={`Elimina la vista ${aperta.label}`}>
          <p>Eliminare la vista «{aperta.label}»? Le scelte qui sotto restano come sono.</p>
          <div className="azioni">
            <button type="button" className="pericolo" disabled={salvo} onClick={() => void suSalva(viste.filter((v) => v !== aperta), "", `Fatto: vista «${aperta.label}» eliminata.`).then((si) => { if (si) setModulo(null); })}>Elimina</button>
            <button type="button" disabled={salvo} onClick={() => setModulo(null)}>Annulla</button>
          </div>
        </div>
      )}
    </div>
  );
}
