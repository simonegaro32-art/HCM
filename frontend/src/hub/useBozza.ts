// Salvataggio automatico delle bozze personali (W-HUB-010): sul server, solo dell'autore e della sede. Una scrittura alla
// volta e in ordine, dopo una breve pausa. Una bozza non riserva nulla: la conferma ricontrolla sempre tutto.
import { useCallback, useEffect, useRef, useState } from "react";
import { creaBozza, elencoBozze, eliminaBozza, leggiBozza, salvaBozza, type BozzaDettaglio, type CorpoBozza, type Luogo } from "./api";

export const PAUSA_MS = 1500;
export const RIPROVA_MS = 10_000;
/** Bozze recenti da confrontare quando la risposta di una creazione si e persa. */
const DA_CONFRONTARE = 5;
export type StatoBozza = { t: "nulla" } | { t: "salvo" } | { t: "salvata"; quando: string } | { t: "errore"; motivo: "rete" | "campo" | "limite" | "altra_finestra" };

export interface GestoreBozza {
  stato: StatoBozza;
  /** Il contenuto e cambiato: si salva dopo la pausa. */
  cambia(corpo: CorpoBozza): void;
  /** Da qui si continua una bozza esistente. */
  riprendi(b: Pick<BozzaDettaglio, "id" | "version" | "updated_at">): void;
  /** Il lavoro e concluso o scartato: la bozza si elimina. */
  elimina(): Promise<boolean>;
  /** Dopo uno scarto: da qui si scrive una bozza nuova. */
  riparti(): void;
}

/** Stesso contenuto qualunque sia l'ordine delle chiavi (il server puo cambiarlo). */
const ordinato = (_k: string, v: unknown) => (v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : 1))) : v);
const uguali = (a: unknown, b: unknown) => JSON.stringify(a, ordinato) === JSON.stringify(b, ordinato);
const contenuto = (b: BozzaDettaglio | CorpoBozza) => [b.new_request ?? null, b.visit_change ?? null];

export function useBozza(luogo: Luogo): GestoreBozza {
  const [stato, setStato] = useState<StatoBozza>({ t: "nulla" });
  const bozza = useRef<{ id: string; version: number } | null>(null);
  const attesa = useRef<CorpoBozza | null>(null);
  const ultimo = useRef<CorpoBozza | null>(null);
  const incerta = useRef<CorpoBozza | null>(null); // scrittura di cui si e persa la risposta
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const coda = useRef<Promise<void>>(Promise.resolve());
  const chiusa = useRef(false);
  const viva = useRef(true);
  const luogoRef = useRef(luogo);
  luogoRef.current = luogo;

  /** Dopo una risposta persa si guarda che cosa ha davvero il server, prima di riscrivere: niente doppioni. */
  const riallinea = useCallback(async (): Promise<"ok" | "altrove" | "rete"> => {
    const persa = incerta.current;
    if (!persa) return "ok";
    const l = luogoRef.current;
    let candidate: string[];
    if (bozza.current) candidate = [bozza.current.id];
    else {
      const e = await elencoBozze(l, persa.visit_id ?? undefined);
      if (e.tipo !== "ok") return "rete";
      candidate = e.dati.items.filter((b) => (persa.visit_id ? b.visit_id === persa.visit_id : b.kind === "nuova_richiesta")).sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1)).slice(0, DA_CONFRONTARE).map((b) => b.id);
    }
    for (const id of candidate) {
      const d = await leggiBozza(l, id);
      if (d.tipo !== "ok") { if (d.tipo === "problema" && d.problema.stato === 404) { if (bozza.current) return "altrove"; continue; } return "rete"; }
      if (uguali(contenuto(d.dati), contenuto(persa))) { bozza.current = { id, version: d.dati.version }; ultimo.current = persa; incerta.current = null; return "ok"; }
      if (bozza.current ? d.dati.version !== bozza.current.version : persa.visit_id) return "altrove";
    }
    incerta.current = null; // non era arrivata
    return "ok";
  }, []);

  const scrivi = useCallback(() => {
    clearTimeout(timer.current);
    coda.current = coda.current.then(async () => {
      const corpo = attesa.current;
      if (!corpo || chiusa.current) return;
      attesa.current = null;
      if (!incerta.current && uguali(corpo, ultimo.current)) return;
      if (viva.current) setStato({ t: "salvo" });
      const dopo = () => {
        attesa.current ??= corpo; // se intanto si e scritto altro, vale l'ultimo
        if (!viva.current) return;
        setStato({ t: "errore", motivo: "rete" });
        clearTimeout(timer.current);
        timer.current = setTimeout(() => scriviRef.current(), RIPROVA_MS);
      };
      const r = await riallinea();
      if (r === "rete") return dopo();
      if (r === "altrove") { chiusa.current = true; if (viva.current) setStato({ t: "errore", motivo: "altra_finestra" }); return; }
      if (uguali(corpo, ultimo.current)) { if (viva.current) setStato({ t: "salvata", quando: new Date().toISOString() }); return; }
      const { visit_id: _v, ...parte } = corpo;
      const e = bozza.current ? await salvaBozza(luogoRef.current, bozza.current.id, bozza.current.version, parte) : await creaBozza(luogoRef.current, corpo);
      if (e.tipo === "ok") {
        bozza.current = { id: e.dati.id, version: e.dati.version };
        ultimo.current = corpo;
        if (viva.current) setStato({ t: "salvata", quando: e.dati.updated_at });
        return;
      }
      if (e.tipo === "rete" || (e.tipo === "problema" && e.problema.stato >= 500)) { incerta.current = corpo; return dopo(); }
      // 401 e sede non valida: se ne accorge la pagina alla prossima azione; una bozza non deve interrompere il lavoro
      const p = e.tipo === "problema" ? e.problema : undefined;
      const altrove = p?.stato === 412 || p?.stato === 404 || p?.code === "bozza_gia_presente";
      if (altrove) chiusa.current = true; // un'altra finestra la sta usando: nessuna sovrascrittura silenziosa
      if (viva.current) setStato({ t: "errore", motivo: altrove ? "altra_finestra" : p?.code === "limite_raggiunto" ? "limite" : p?.stato === 422 ? "campo" : "rete" });
    }).catch(() => undefined);
  }, [riallinea]);
  const scriviRef = useRef(scrivi);
  scriviRef.current = scrivi;

  useEffect(() => {
    viva.current = true;
    return () => { viva.current = false; if (attesa.current) scrivi(); };
  }, [scrivi]);

  const cambia = useCallback((corpo: CorpoBozza) => {
    if (chiusa.current) return;
    attesa.current = corpo;
    clearTimeout(timer.current);
    timer.current = setTimeout(scrivi, PAUSA_MS);
  }, [scrivi]);
  const riprendi = useCallback((b: Pick<BozzaDettaglio, "id" | "version" | "updated_at">) => {
    chiusa.current = false;
    bozza.current = { id: b.id, version: b.version };
    incerta.current = null;
    setStato({ t: "salvata", quando: b.updated_at });
  }, []);
  const elimina = useCallback(async () => {
    clearTimeout(timer.current);
    attesa.current = null;
    chiusa.current = true;
    await coda.current;
    clearTimeout(timer.current);
    await riallinea().catch(() => undefined); // una creazione senza risposta puo aver lasciato una bozza
    const b = bozza.current;
    if (!b) return true;
    const e = await eliminaBozza(luogoRef.current, b.id);
    const fatto = e.tipo === "ok" || (e.tipo === "problema" && e.problema.stato === 404);
    if (fatto) bozza.current = null;
    return fatto;
  }, [riallinea]);
  const riparti = useCallback(() => {
    chiusa.current = false;
    bozza.current = null;
    ultimo.current = null;
    incerta.current = null;
    setStato({ t: "nulla" });
  }, []);
  return { stato, cambia, riprendi, elimina, riparti };
}
