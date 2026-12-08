// Scelta dell'area: «#/piattaforma» apre l'area del gestore piattaforma (accesso separato); altrimenti l'hub d'azienda.
// Cambiare area smonta l'altra: nessuno stato condiviso tra i due accessi.
import { useEffect, useState } from "react";
import App from "./App";
import Piattaforma from "./piattaforma/Piattaforma";

export const PERCORSO_PIATTAFORMA = "#/piattaforma";

export default function Radice() {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const cambia = () => setHash(window.location.hash);
    window.addEventListener("hashchange", cambia);
    return () => window.removeEventListener("hashchange", cambia);
  }, []);
  return hash === PERCORSO_PIATTAFORMA ? <Piattaforma /> : <App />;
}
