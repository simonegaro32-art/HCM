import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";

export const RILETTURA_MS = 30_000;

/**
 * Rilegge quando la schermata è davanti: subito, ogni 30 secondi e quando l'app torna in primo piano. Una visita appena confermata
 * dalla sede compare così senza fare nulla (CA-HUB-031-01). In background non si legge niente.
 */
export function useRilettura(attiva: boolean, rileggi: () => Promise<void>, ogni = RILETTURA_MS) {
  const fn = useRef(rileggi);
  fn.current = rileggi;
  useEffect(() => {
    if (!attiva) return;
    const ora = () => {
      if (AppState.currentState === "active") void fn.current();
    };
    void fn.current();
    const id = setInterval(ora, ogni);
    const app = AppState.addEventListener("change", (s) => {
      if (s === "active") void fn.current();
    });
    return () => {
      clearInterval(id);
      app.remove();
    };
  }, [attiva, rileggi, ogni]);
}

/** L'orologio della schermata: cambia ogni 30 secondi. */
export function useAdesso(): number {
  const [n, setN] = useState(() => Date.now());
  const batti = useCallback(() => setN(Date.now()), []);
  useEffect(() => {
    const id = setInterval(batti, RILETTURA_MS);
    return () => clearInterval(id);
  }, [batti]);
  return n;
}
