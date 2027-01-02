// «Disponi la pagina» (W-REP-001, DEC-204): quali gruppi vedere e in che ordine. Vale solo per chi lo fa; non cambia le definizioni.
import { useEffect, useId, useRef, useState } from "react";
import { GRUPPI } from "./api";
import { NOME_PANNELLO, type Pannello } from "./scelte";

const PARTENZA: Pannello[] = [...GRUPPI.map((g) => ({ panel: g.gruppo, visible: true })), { panel: "motivi", visible: true }];

export default function Disponi({ pannelli, salvo, suSalva, suChiudi }: { pannelli: Pannello[]; salvo: boolean; suSalva: (p: Pannello[]) => void; suChiudi: () => void }) {
  const uid = useId();
  const [voci, setVoci] = useState(pannelli);
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => titolo.current?.focus(), []);
  const sposta = (i: number, verso: 1 | -1) => setVoci((v) => {
    const n = v.slice();
    const x = n[i], y = n[i + verso];
    if (x && y) { n[i] = y; n[i + verso] = x; }
    return n;
  });
  const nessuno = voci.every((v) => !v.visible);
  return (
    <form className="modulo modulo-largo sezione" aria-labelledby={uid} onSubmit={(e) => { e.preventDefault(); if (!nessuno && !salvo) suSalva(voci); }}>
      <h2 id={uid} ref={titolo} tabIndex={-1}>Disponi la pagina</h2>
      <p>Scegli quali gruppi vedere e in che ordine. Vale solo per te.</p>
      <ol className="disponi">
        {voci.map((v, i) => (
          <li key={v.panel}>
            <label className="opzione"><input type="checkbox" checked={v.visible ?? true} onChange={(e) => setVoci((t) => t.map((x, j) => (j === i ? { ...x, visible: e.target.checked } : x)))} /> {NOME_PANNELLO[v.panel]}</label>
            <button type="button" disabled={i === 0} aria-label={`Sposta su ${NOME_PANNELLO[v.panel]}`} onClick={() => sposta(i, -1)}>Sposta su</button>
            <button type="button" disabled={i === voci.length - 1} aria-label={`Sposta giù ${NOME_PANNELLO[v.panel]}`} onClick={() => sposta(i, 1)}>Sposta giù</button>
          </li>
        ))}
      </ol>
      {nessuno && <p role="alert" className="messaggio errore">Errore: lascia almeno un gruppo.</p>}
      <div className="azioni">
        <button type="submit" className="primaria" disabled={salvo || nessuno}>{salvo ? "Salvataggio…" : "Salva disposizione"}</button>
        <button type="button" disabled={salvo} onClick={() => setVoci(PARTENZA)}>Torna a quella di partenza</button>
        <button type="button" disabled={salvo} onClick={suChiudi}>Annulla</button>
      </div>
    </form>
  );
}
