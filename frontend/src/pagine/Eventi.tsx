// Pagina di prova caricata a richiesta (lazy loading, W-ARC-003): eventi della sede attiva. Nessuna funzione di
// dominio prima di M04. 401/404/409 sono gestiti da `useDatiSede` (accesso o scelta sede).
import { useCallback } from "react";
import { eventi, type Client } from "../api/client";
import { useDatiSede, useSede, type EsitoDati } from "../contesto/sede";

export default function Eventi({ client }: { client: Client }) {
  const { sede } = useSede();
  const carica = useCallback(async (segnale: AbortSignal): Promise<EsitoDati<Awaited<ReturnType<typeof eventi>> & { tipo: "ok" }>> => {
    const e = await eventi(client, `site:${sede.id}`, 0, undefined, segnale);
    return e.tipo === "ok" ? { tipo: "ok", dati: e } : { tipo: "stato", codice: e.codice };
  }, [client, sede.id]);
  const stato = useDatiSede(carica);
  if (stato.tipo === "carico") return <p>Caricamento…</p>;
  if (stato.tipo === "rete") return <p role="alert" className="messaggio attenzione">Attenzione: server non raggiungibile. Riprova tra poco.</p>;
  if (stato.tipo === "stato") {
    return stato.codice === 403 ? (
      <p role="alert" className="messaggio errore">Errore: accesso negato dal server ({stato.codice})</p>
    ) : (
      <p role="alert" className="messaggio errore">Errore: risposta inattesa del server ({stato.codice})</p>
    );
  }
  if (stato.dati.eventi.length === 0) return <p>Nessun evento per questa sede.</p>;
  return (
    <ul aria-label="eventi">
      {stato.dati.eventi.map((e) => (
        <li key={e.event_id}>{e.event_type}</li>
      ))}
    </ul>
  );
}
