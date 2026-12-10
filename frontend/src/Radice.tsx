// Scelta dell'area: «#/piattaforma» apre l'area del gestore piattaforma (accesso separato); altrimenti l'hub d'azienda.
// Cambiare area smonta l'altra: nessuno stato condiviso tra i due accessi.
import { useEffect, useMemo, useState } from "react";
import App from "./App";
import { creaClientConSessione, type Client } from "./api/client";
import type { LinkEmail } from "./api/link";
import { PaginaLink } from "./componenti/LinkEmail";
import Piattaforma from "./piattaforma/Piattaforma";

export const PERCORSO_PIATTAFORMA = "#/piattaforma";

export default function Radice({ link: iniziale = null, client: dato }: { link?: LinkEmail | null; client?: Client }) {
  const [link, setLink] = useState<LinkEmail | null>(iniziale);
  const clientLink = useMemo(() => (link ? (dato ?? creaClientConSessione(window.location.origin).client) : null), [link, dato]);
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const cambia = () => setHash(window.location.hash);
    window.addEventListener("hashchange", cambia);
    return () => window.removeEventListener("hashchange", cambia);
  }, []);
  if (link && clientLink) return <PaginaLink client={clientLink} link={link} suFine={() => setLink(null)} />;
  return hash === PERCORSO_PIATTAFORMA ? <Piattaforma /> : <App />;
}
