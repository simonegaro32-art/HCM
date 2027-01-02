// Urgenze e disponibilità, da qualunque pagina dell'hub (W-CHT-004, W-CHT-006). Il segnale dice solo da quanto l'hub non si usa:
// non allunga la sessione e non registra che cosa si fa.
import { useCallback, useEffect, useRef, useState } from "react";
import type { Client } from "../api/client";
import { leggiUrgenze, mandaPresenza, SEGNALE_MS, type ElencoUrgenze, type Io } from "./urgenze";

/** Letture lasciate in attesa prima di abbandonarne una e riprovare. */
const ATTESE = 3;
type Luogo = { client: Client; tenantId: string; siteId: string } | null;

/** Le urgenze aperte della sede. `nonLette`: l'ultima lettura non è riuscita e ciò che si vede può essere vecchio. */
export function useUrgenze(luogo: Luogo, ogni: number, scaduta: () => void) {
  const [stato, setStato] = useState<{ sede: string; dati: ElencoUrgenze | null; nonLette: boolean; negate: boolean } | null>(null);
  const [giro, setGiro] = useState(0);
  const sede = luogo?.siteId;
  const negate = stato !== null && stato.sede === sede && stato.negate;
  const { client, tenantId } = luogo ?? {};
  useEffect(() => { if (!sede) setStato(null); }, [sede]); // uscito: chi entra dopo non trova i dati né i rifiuti di chi c'era prima
  useEffect(() => {
    if (!client || !tenantId || !sede || negate) return;
    let c = new AbortController();
    let inCorso = false;
    let attese = 0;
    const nonRiuscita = () => setStato((p) => ({ sede, dati: p?.sede === sede ? p.dati : null, nonLette: true, negate: false }));
    const leggi = () => {
      if (inCorso) {
        nonRiuscita(); // server lento: si aspetta e si dice, altrimenti le urgenze sembrerebbero di adesso
        if (++attese < ATTESE) return;
      }
      inCorso = true;
      attese = 0;
      c.abort(); // una risposta vecchia non copre una nuova
      c = new AbortController();
      const { signal } = c;
      void leggiUrgenze({ client, tenantId, siteId: sede }, "aperte", signal).then((e) => {
        if (signal.aborted) return;
        inCorso = false;
        if (e.tipo === "ok") return setStato({ sede, dati: e.dati, nonLette: false, negate: false });
        if (e.tipo === "scaduta") return scaduta();
        if (e.tipo === "problema" && e.problema.stato === 403) return setStato({ sede, dati: null, nonLette: false, negate: true });
        nonRiuscita();
      }, () => undefined);
    };
    leggi();
    const t = setInterval(leggi, ogni);
    return () => { clearInterval(t); c.abort(); };
  }, [client, tenantId, sede, negate, ogni, giro, scaduta]);
  const rileggi = useCallback(() => setGiro((n) => n + 1), []);
  const mio = stato?.sede === sede ? stato : null;
  return { urgenze: mio?.dati ?? null, nonLette: mio?.nonLette ?? false, rileggi };
}

/** Oltre, il segnale si considera non arrivato: l'hub non deve dire «disponibile» se il server non lo sa. */
const RISPOSTA_MS = 20_000;
const USO = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"] as const;

/** Dice al server che l'hub è aperto e da quanto non si usa. `cambia`: «non disponibile» e ritorno, detti dalla persona. */
export function usePresenza(luogo: Luogo, scaduta: () => void, suCambio: () => void) {
  const [stato, setStato] = useState<{ sede: string; io: Io | null; errore: boolean; negata: boolean } | null>(null);
  const [inCorso, setInCorso] = useState(false);
  /** Che cosa ha chiesto la persona, se non è confermato. */
  const [chiesto, setChiesto] = useState<boolean | null>(null);
  const uso = useRef(Date.now());
  const numero = useRef(0);
  const sede = luogo?.siteId;
  const { client, tenantId } = luogo ?? {};
  const negata = stato !== null && stato.sede === sede && stato.negata;
  const cambiato = useRef(suCambio);
  cambiato.current = suCambio;
  const adesso = useRef(luogo);
  adesso.current = luogo;
  useEffect(() => { setChiesto(null); setInCorso(false); if (!sede) setStato(null); }, [sede]);
  const manda = useCallback(async (non?: boolean, segnale?: AbortSignal): Promise<boolean> => {
    if (!client || !tenantId || !sede) return false;
    const partenza = adesso.current;
    const n = ++numero.current;
    const c = new AbortController();
    const ferma = () => c.abort();
    segnale?.addEventListener("abort", ferma);
    let sveglia: ReturnType<typeof setTimeout> | undefined;
    const e = await Promise.race([
      mandaPresenza({ client, tenantId, siteId: sede }, { idle_seconds: Math.min(86_400, Math.max(0, Math.floor((Date.now() - uso.current) / 1000))), ...(non === undefined ? {} : { unavailable: non }) }, c.signal).catch(() => null),
      new Promise<null>((basta) => { sveglia = setTimeout(() => { ferma(); basta(null); }, RISPOSTA_MS); }),
    ]);
    clearTimeout(sveglia);
    segnale?.removeEventListener("abort", ferma);
    if (segnale?.aborted || adesso.current !== partenza) return false; // intanto si è cambiata sede, o si è usciti
    if (e?.tipo === "scaduta") { scaduta(); return false; }
    if (n !== numero.current && non === undefined) return false; // intanto la persona ha cambiato: vale quella risposta
    const no = e?.tipo === "problema" && e.problema.stato === 403;
    setStato((p) => ({ sede, io: e?.tipo === "ok" ? e.dati : p?.sede === sede ? p.io : null, errore: e?.tipo !== "ok", negata: no }));
    return e?.tipo === "ok";
  }, [client, tenantId, sede, scaduta]);
  useEffect(() => {
    if (!client || !sede || negata) return;
    const c = new AbortController();
    let ultimo = Date.now();
    const invia = () => { ultimo = Date.now(); void manda(undefined, c.signal); };
    const usato = () => {
      const fermo = Date.now() - uso.current;
      uso.current = Date.now();
      if (fermo > SEGNALE_MS && Date.now() - ultimo > 5_000) invia(); // è tornata: si sa subito
    };
    uso.current = Date.now(); // ha appena scelto la sede
    invia();
    const t = setInterval(invia, SEGNALE_MS);
    for (const nome of USO) document.addEventListener(nome, usato, { passive: true, capture: true });
    return () => { c.abort(); clearInterval(t); for (const nome of USO) document.removeEventListener(nome, usato, { capture: true }); };
  }, [client, sede, negata, manda]);
  const cambia = useCallback(async (non: boolean) => {
    const partenza = adesso.current;
    setInCorso(true);
    setChiesto(null);
    uso.current = Date.now();
    const ok = await manda(non);
    if (adesso.current !== partenza) return;
    setInCorso(false);
    setChiesto(ok ? null : non);
    cambiato.current();
  }, [manda]);
  const mio = stato?.sede === sede ? stato : null;
  const io = mio?.negata ? null : (mio?.io ?? null);
  // resta scritto finché non si riprova o finché un segnale dopo dice che era arrivato
  const nonSalvato = chiesto !== null && io !== null && (mio?.errore === true || io.unavailable !== chiesto);
  return { io, errore: mio?.errore === true && !mio.negata, inCorso, cambia, nonSalvato };
}
export type Presenza = ReturnType<typeof usePresenza>;
