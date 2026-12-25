// Salvataggio automatico delle bozze personali (W-HUB-010): sul server, solo dell'autore e della sede. Una scrittura alla
// volta e in ordine, dopo una breve pausa. Una bozza non riserva nulla: la conferma ricontrolla sempre tutto.
import { useCallback, useEffect, useRef, useState } from "react";
import { creaBozza, eliminaBozza, salvaBozza, type BozzaDettaglio, type CorpoBozza, type Luogo } from "./api";

export const PAUSA_MS = 1500;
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

const uguali = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export function useBozza(luogo: Luogo): GestoreBozza {
  const [stato, setStato] = useState<StatoBozza>({ t: "nulla" });
  const bozza = useRef<{ id: string; version: number } | null>(null);
  const attesa = useRef<CorpoBozza | null>(null);
  const ultimo = useRef<CorpoBozza | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const coda = useRef<Promise<void>>(Promise.resolve());
  const chiusa = useRef(false);
  const viva = useRef(true);
  const luogoRef = useRef(luogo);
  luogoRef.current = luogo;

  const scrivi = useCallback(() => {
    clearTimeout(timer.current);
    coda.current = coda.current.then(async () => {
      const corpo = attesa.current;
      if (!corpo || chiusa.current) return;
      attesa.current = null;
      if (uguali(corpo, ultimo.current)) return;
      if (viva.current) setStato({ t: "salvo" });
      const { visit_id: _v, ...parte } = corpo;
      const e = bozza.current ? await salvaBozza(luogoRef.current, bozza.current.id, bozza.current.version, parte) : await creaBozza(luogoRef.current, corpo);
      if (e.tipo === "ok") {
        bozza.current = { id: e.dati.id, version: e.dati.version };
        ultimo.current = corpo;
        if (viva.current) setStato({ t: "salvata", quando: e.dati.updated_at });
        return;
      }
      // 401 e sede non valida: se ne accorge la pagina alla prossima azione; una bozza non deve interrompere il lavoro
      const p = e.tipo === "problema" ? e.problema : undefined;
      const altrove = p?.stato === 412 || p?.stato === 404 || p?.code === "bozza_gia_presente";
      if (altrove) chiusa.current = true; // un'altra finestra la sta usando: nessuna sovrascrittura silenziosa
      if (viva.current) setStato({ t: "errore", motivo: altrove ? "altra_finestra" : p?.code === "limite_raggiunto" ? "limite" : p?.stato === 422 ? "campo" : "rete" });
    }).catch(() => undefined);
  }, []);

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
    setStato({ t: "salvata", quando: b.updated_at });
  }, []);
  const elimina = useCallback(async () => {
    clearTimeout(timer.current);
    attesa.current = null;
    chiusa.current = true;
    await coda.current;
    const b = bozza.current;
    if (!b) return true;
    const e = await eliminaBozza(luogoRef.current, b.id);
    const fatto = e.tipo === "ok" || (e.tipo === "problema" && e.problema.stato === 404);
    if (fatto) bozza.current = null;
    return fatto;
  }, []);
  const riparti = useCallback(() => {
    chiusa.current = false;
    bozza.current = null;
    ultimo.current = null;
    setStato({ t: "nulla" });
  }, []);
  return { stato, cambia, riprendi, elimina, riparti };
}
