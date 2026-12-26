import { useSyncExternalStore } from "react";

import { useStatoApp } from "../stato";
import type { Istantanea, Lavoro } from "./lavoro-pura";

/** Il lavoro dell'account e ciò che sa adesso. Solo nelle schermate di lavoro, che esistono con la sessione pronta. */
export function useLavoro(): { lavoro: Lavoro; s: Istantanea } {
  const stato = useStatoApp();
  if (stato.fase !== "pronta") throw new Error("schermata di lavoro senza sessione");
  const { lavoro } = stato;
  return { lavoro, s: useSyncExternalStore(lavoro.iscrivi, lavoro.istantanea) };
}
