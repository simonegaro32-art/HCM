// Pagina di prova caricata a richiesta (lazy loading, W-ARC-003). Nessuna funzione di dominio prima di M04.
import { useEffect, useState } from "react";
import { eventi, type Client, type EsitoEventi } from "../api/client";

export default function Eventi({ client }: { client: Client }) {
  const [esito, setEsito] = useState<EsitoEventi | null>(null);
  useEffect(() => {
    let attivo = true;
    void eventi(client, "sede", 0).then((e) => attivo && setEsito(e));
    return () => {
      attivo = false;
    };
  }, [client]);
  if (esito === null) return <p>Caricamento…</p>;
  if (esito.tipo === "negato") return <p role="alert">Accesso negato dal server ({esito.codice})</p>;
  if (esito.tipo === "errore") return <p role="alert">Errore del server ({esito.codice})</p>;
  return (
    <ul aria-label="eventi">
      {esito.eventi.map((e) => (
        <li key={e.event_id}>{e.event_type}</li>
      ))}
    </ul>
  );
}
