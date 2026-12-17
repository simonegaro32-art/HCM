// Modifica del turno di un operatore in un giorno (UI-RES-04): righe di lavoro e pausa in ore locali della sede. Le pause
// le inserisce solo chi organizza (BR-RES-002: il sistema non le sposta né le aggiunge). Il salvataggio crea una nuova
// revisione: l'esito si mostra solo dopo la risposta del server.
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import type { Esito } from "../operatori/api";
import { creaTurno, modificaTurno, type SegmentoIngresso, type TipoSegmento, type Turno } from "./api";
import type { ContestoTurni } from "./contesto";
import { TESTO_RETE } from "./testi";

interface Riga { chiave: number; kind: TipoSegmento; start: string; end: string }

/** Le pause interne tornano nell'intervallo di lavoro da cui erano state tolte: la modifica riparte dagli orari pieni. */
export function righeDaTurno(t: Turno | undefined): Omit<Riga, "chiave">[] {
  if (!t) return [{ kind: "lavoro", start: "08:00", end: "14:00" }];
  const lavori: { start: string; end: string }[] = [];
  const pause: { start: string; end: string }[] = [];
  // Fine della catena di pause contigue che parte dalla fine dell'ultimo lavoro (undefined = nessuna catena).
  let catena: string | undefined;
  for (const s of t.segments) {
    const ultimo = lavori[lavori.length - 1];
    if (s.kind === "pausa") {
      pause.push({ start: s.local_start, end: s.local_end });
      catena = (catena ?? ultimo?.end) === s.local_start ? s.local_end : undefined;
      continue;
    }
    if (ultimo && catena === s.local_start) ultimo.end = s.local_end;
    else lavori.push({ start: s.local_start, end: s.local_end });
    catena = undefined;
  }
  // L'ora «24:00» non entra in un campo orario: si mostra «00:00» (= mezzanotte, ritorna 24:00 al salvataggio).
  const mostra = (o: { start: string; end: string }) => ({ start: o.start, end: o.end === "24:00" ? "00:00" : o.end });
  return [...lavori.map((l) => ({ kind: "lavoro" as const, ...mostra(l) })), ...pause.map((p) => ({ kind: "pausa" as const, ...mostra(p) }))];
}

const ORA = /^(?:[01]\d|2[0-3]):[0-5]\d$/;

export default function Editor({ ctx, operatore, nome, giorno, etichettaGiorno, turno, suFatto, suAnnulla, suInvio }: {
  ctx: ContestoTurni; operatore: string; nome: string; giorno: string; etichettaGiorno: string; turno: Turno | undefined;
  suFatto(t: Turno): void; suAnnulla(): void; suInvio(inCorso: boolean): void;
}) {
  const id = useId();
  const prossima = useRef(0);
  const nuove = (r: Omit<Riga, "chiave">[]) => r.map((x) => ({ ...x, chiave: (prossima.current += 1) }));
  const [righe, setRighe] = useState<Riga[]>(() => nuove(righeDaTurno(turno)));
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => { titolo.current?.focus(); }, []);

  const cambia = (chiave: number, campo: "kind" | "start" | "end", valore: string) =>
    setRighe((r) => r.map((x) => (x.chiave === chiave ? { ...x, [campo]: valore } : x)));

  async function salva(segmenti: SegmentoIngresso[], azione: string) {
    if (invio) return;
    const sbagliata = segmenti.findIndex((s) => !ORA.test(s.start) || !(ORA.test(s.end) || s.end === "24:00"));
    if (sbagliata >= 0) { setErrore(`Errore: scrivi l'ora come HH:MM (riga ${sbagliata + 1}).`); return; }
    setInvio(true);
    suInvio(true);
    setErrore(undefined);
    const e: Esito<Turno> = turno
      ? await modificaTurno(ctx.client, ctx.tenantId, ctx.siteId, turno.id, segmenti)
      : await creaTurno(ctx.client, ctx.tenantId, ctx.siteId, operatore, giorno, segmenti);
    setInvio(false);
    suInvio(false);
    if (e.tipo === "ok") { suFatto(e.dati); return; }
    setErrore(e.tipo === "rete" ? TESTO_RETE(azione) : ctx.fallimento(e, azione));
  }

  // Fine «00:00» = mezzanotte di fine giornata.
  const segmenti = (): SegmentoIngresso[] => righe.map((r) => ({ kind: r.kind, start: r.start, end: r.end === "00:00" ? "24:00" : r.end }));
  const aiuto = `${id}-aiuto`;
  return (
    <section aria-labelledby={`${id}-titolo`} className="sezione">
      <h3 id={`${id}-titolo`} ref={titolo} tabIndex={-1}>Turno di {nome}, {etichettaGiorno}</h3>
      <p id={aiuto}>Orari nel fuso della sede. Più intervalli di lavoro = turno spezzato. Una pausa va dentro un intervallo di lavoro. Fine 00:00 = mezzanotte.</p>
      <table>
        <caption>Righe del turno</caption>
        <thead><tr><th scope="col">Riga</th><th scope="col">Tipo</th><th scope="col">Inizio</th><th scope="col">Fine</th><th scope="col">Azioni</th></tr></thead>
        <tbody>
          {righe.map((r, i) => (
            <tr key={r.chiave}>
              <th scope="row">{i + 1}</th>
              <td>
                <select aria-label={`Tipo della riga ${i + 1}`} value={r.kind} onChange={(e) => cambia(r.chiave, "kind", e.target.value)}>
                  <option value="lavoro">Lavoro</option>
                  <option value="pausa">Pausa</option>
                </select>
              </td>
              <td>
                <input aria-label={`Inizio della riga ${i + 1}`} type="time" value={r.start} aria-describedby={aiuto} onChange={(e) => cambia(r.chiave, "start", e.target.value)} required />
              </td>
              <td>
                <input aria-label={`Fine della riga ${i + 1}`} type="time" value={r.end} aria-describedby={aiuto} onChange={(e) => cambia(r.chiave, "end", e.target.value)} required />
              </td>
              <td><button type="button" onClick={() => setRighe((x) => x.filter((y) => y.chiave !== r.chiave))}>Togli riga {i + 1}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="azioni">
        <button type="button" disabled={righe.length >= 12} onClick={() => setRighe((x) => [...x, ...nuove([{ kind: "lavoro", start: "14:00", end: "18:00" }])])}>Aggiungi lavoro</button>
        <button type="button" disabled={righe.length >= 12} onClick={() => setRighe((x) => [...x, ...nuove([{ kind: "pausa", start: "12:00", end: "12:30" }])])}>Aggiungi pausa</button>
      </div>
      <Messaggio testo={errore} />
      <div className="azioni">
        <button type="button" className="primaria" disabled={invio || righe.length === 0} onClick={() => void salva(segmenti(), "Il salvataggio del turno")}>{invio ? "Salvataggio…" : "Salva turno"}</button>
        {turno && turno.segments.length > 0 && (
          <button type="button" disabled={invio} onClick={() => void salva([], "La rimozione del turno")}>Togli il turno di questo giorno</button>
        )}
        <button type="button" disabled={invio} onClick={suAnnulla}>Annulla</button>
      </div>
    </section>
  );
}
