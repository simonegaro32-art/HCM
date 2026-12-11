// Modulo di una revisione di prestazione: durata (minuti), ruoli (qualifica + numero) e dotazioni (tipo, eventualmente
// legata a un ruolo). Due passi: compilazione e riepilogo da confermare (UI-PR-02). Si possono scegliere solo
// qualifiche e tipi attivi; il server ripete il controllo (422).
import { useId, useState } from "react";
import type { BloccoRevisione, Revisione, Voce } from "./api";
import { minutiInSecondi, secondiInMinutiCampo, secondiInParole } from "./tempo";

interface RigaRuolo { qualifica: string; numero: string }
interface RigaDotazione { tipo: string; ruolo: string }

export interface PropsModulo {
  iniziale?: Revisione | undefined;
  qualifiche: Voce[];
  dotazioni: Voce[];
  /** Testo del pulsante finale e spiegazione sopra il riepilogo. */
  conferma: string;
  spiegazione: string;
  invio: boolean;
  errore?: string | undefined;
  suInvia(blocco: BloccoRevisione): void;
  suAnnulla(): void;
}

const etichetta = (v: Voce | undefined, id: string) => (v ? `${v.label} (${v.code})` : `elemento ${id.slice(0, 8)}`);

export default function ModuloRevisione({ iniziale, qualifiche, dotazioni, conferma, spiegazione, invio, errore, suInvia, suAnnulla }: PropsModulo) {
  const id = useId();
  const [minuti, setMinuti] = useState(iniziale ? secondiInMinutiCampo(iniziale.duration_s) : "");
  const [ruoli, setRuoli] = useState<RigaRuolo[]>(iniziale ? iniziale.roles.map((r) => ({ qualifica: r.qualification_id, numero: String(r.count) })) : []);
  const [dot, setDot] = useState<RigaDotazione[]>(iniziale ? iniziale.equipment.map((d) => ({ tipo: d.equipment_type_id, ruolo: d.role_qualification_id ?? "" })) : []);
  const [passo, setPasso] = useState<"modulo" | "riepilogo">("modulo");
  const [locale, setLocale] = useState<string | undefined>();

  const q = new Map(qualifiche.map((v) => [v.id, v]));
  const d = new Map(dotazioni.map((v) => [v.id, v]));

  /** Opzioni: le voci attive; una voce gia scelta ma ora disattivata resta visibile ma non scegliibile. */
  const opzioni = (tutte: Voce[], corrente: string) => (
    <>
      <option value="">Scegli…</option>
      {tutte.filter((v) => v.active || v.id === corrente).map((v) => (
        <option key={v.id} value={v.id} disabled={!v.active}>{v.label} ({v.code}){v.active ? "" : " – disattivata"}</option>
      ))}
    </>
  );

  function leggi(): { blocco: BloccoRevisione } | { errore: string } {
    const m = minutiInSecondi(minuti);
    if ("errore" in m) return m;
    for (const r of ruoli) {
      if (!r.qualifica) return { errore: "Scegli la qualifica in ogni riga dei ruoli, oppure togli la riga." };
      if (!/^\d{1,2}$/.test(r.numero) || Number(r.numero) < 1 || Number(r.numero) > 20) return { errore: "Il numero di operatori di ogni ruolo deve essere tra 1 e 20." };
    }
    if (new Set(ruoli.map((r) => r.qualifica)).size !== ruoli.length) return { errore: "La stessa qualifica compare due volte: usa una riga sola e indica il numero di operatori." };
    for (const x of dot) if (!x.tipo) return { errore: "Scegli il tipo di dotazione in ogni riga, oppure togli la riga." };
    for (const x of dot) if (x.ruolo && !ruoli.some((r) => r.qualifica === x.ruolo)) return { errore: "Una dotazione è legata a un ruolo che non hai tra i ruoli richiesti." };
    const disattive = [...ruoli.map((r) => q.get(r.qualifica)), ...dot.map((x) => d.get(x.tipo))].filter((v) => v && !v.active);
    if (disattive.length > 0) return { errore: "Hai scelto qualifiche o dotazioni disattivate: sostituiscile con elementi attivi o toglile." };
    return {
      blocco: {
        duration_s: m.secondi,
        roles: ruoli.map((r) => ({ qualification_id: r.qualifica, count: Number(r.numero) })),
        equipment: dot.map((x) => ({ equipment_type_id: x.tipo, role_qualification_id: x.ruolo || null })),
      },
    };
  }

  function controlla() {
    const l = leggi();
    if ("errore" in l) return setLocale(l.errore);
    setLocale(undefined);
    setPasso("riepilogo");
  }

  if (passo === "riepilogo") {
    const l = leggi();
    if ("errore" in l) return null;
    const b = l.blocco;
    return (
      <div className="conferma" role="group" aria-label="Riepilogo da confermare">
        <p>{spiegazione}</p>
        <dl className="valori">
          <dt>Durata</dt>
          <dd>{secondiInParole(b.duration_s)}</dd>
          <dt>Ruoli richiesti</dt>
          <dd>{b.roles && b.roles.length > 0 ? b.roles.map((r) => `${r.count} × ${etichetta(q.get(r.qualification_id), r.qualification_id)}`).join("; ") : "Nessuno"}</dd>
          <dt>Dotazioni richieste</dt>
          <dd>
            {b.equipment && b.equipment.length > 0
              ? b.equipment.map((x) => `${etichetta(d.get(x.equipment_type_id), x.equipment_type_id)}${x.role_qualification_id ? ` per ${etichetta(q.get(x.role_qualification_id), x.role_qualification_id)}` : " (per tutta la prestazione)"}`).join("; ")
              : "Nessuna"}
          </dd>
        </dl>
        {errore && <p role="alert" className="messaggio errore">Errore: {errore}</p>}
        <div className="azioni">
          <button type="button" className="primaria" disabled={invio} onClick={() => suInvia(b)}>{conferma}</button>
          <button type="button" disabled={invio} onClick={() => setPasso("modulo")}>Torna alla modifica</button>
        </div>
      </div>
    );
  }

  const idRuoliDisponibili = ruoli.filter((r) => r.qualifica);
  return (
    <div>
      <div className="campo">
        <label htmlFor={`${id}-minuti`}>Durata (in minuti)</label>
        <input id={`${id}-minuti`} type="text" inputMode="decimal" value={minuti} onChange={(ev) => { setMinuti(ev.target.value); setLocale(undefined); }} aria-describedby={`${id}-aiuto-min`} />
        <p id={`${id}-aiuto-min`} className="aiuto">Da 1 secondo a 1440 minuti. Si possono usare i decimali, per esempio 1,5.</p>
      </div>

      <fieldset>
        <legend>Ruoli richiesti</legend>
        {ruoli.length === 0 && <p>Nessun ruolo richiesto.</p>}
        {ruoli.map((r, i) => (
          <div key={i} className="filtri">
            <div className="campo">
              <label htmlFor={`${id}-q${i}`}>Qualifica del ruolo {i + 1}</label>
              <select id={`${id}-q${i}`} value={r.qualifica} onChange={(ev) => setRuoli(ruoli.map((x, j) => (j === i ? { ...x, qualifica: ev.target.value } : x)))}>{opzioni(qualifiche, r.qualifica)}</select>
            </div>
            <div className="campo">
              <label htmlFor={`${id}-n${i}`}>Numero di operatori del ruolo {i + 1}</label>
              <input id={`${id}-n${i}`} type="text" inputMode="numeric" value={r.numero} onChange={(ev) => setRuoli(ruoli.map((x, j) => (j === i ? { ...x, numero: ev.target.value } : x)))} />
            </div>
            <button type="button" onClick={() => setRuoli(ruoli.filter((_, j) => j !== i))}>Togli il ruolo {i + 1}</button>
          </div>
        ))}
        <button type="button" onClick={() => setRuoli([...ruoli, { qualifica: "", numero: "1" }])}>Aggiungi ruolo</button>
      </fieldset>

      <fieldset>
        <legend>Dotazioni richieste</legend>
        {dot.length === 0 && <p>Nessuna dotazione richiesta.</p>}
        {dot.map((x, i) => (
          <div key={i} className="filtri">
            <div className="campo">
              <label htmlFor={`${id}-t${i}`}>Tipo della dotazione {i + 1}</label>
              <select id={`${id}-t${i}`} value={x.tipo} onChange={(ev) => setDot(dot.map((y, j) => (j === i ? { ...y, tipo: ev.target.value } : y)))}>{opzioni(dotazioni, x.tipo)}</select>
            </div>
            <div className="campo">
              <label htmlFor={`${id}-r${i}`}>Ruolo della dotazione {i + 1}</label>
              <select id={`${id}-r${i}`} value={x.ruolo} onChange={(ev) => setDot(dot.map((y, j) => (j === i ? { ...y, ruolo: ev.target.value } : y)))}>
                <option value="">Per tutta la prestazione</option>
                {idRuoliDisponibili.map((r) => <option key={r.qualifica} value={r.qualifica}>{etichetta(q.get(r.qualifica), r.qualifica)}</option>)}
              </select>
            </div>
            <button type="button" onClick={() => setDot(dot.filter((_, j) => j !== i))}>Togli la dotazione {i + 1}</button>
          </div>
        ))}
        <button type="button" onClick={() => setDot([...dot, { tipo: "", ruolo: "" }])}>Aggiungi dotazione</button>
      </fieldset>

      {locale && <p role="alert" className="messaggio errore">Errore: {locale}</p>}
      <div className="azioni">
        <button type="button" className="primaria" onClick={controlla}>Controlla il riepilogo</button>
        <button type="button" onClick={suAnnulla}>Annulla</button>
      </div>
    </div>
  );
}
