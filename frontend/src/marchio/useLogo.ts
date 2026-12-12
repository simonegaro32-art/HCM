// Logo dell'azienda come object URL da Blob: scaricato col client autenticato, rifatto solo quando cambia l'impronta,
// revocato quando cambia o allo smontaggio. Qualunque errore = nessun logo, senza rumore.
import { useEffect, useState } from "react";
import type { Client } from "../api/client";
import { scaricaLogo } from "./api";

export function useLogoUrl(client: Client, tenantId: string | undefined, impronta: string | null | undefined): string | null {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    setUrl(null);
    if (!tenantId || !impronta) return;
    const c = new AbortController();
    let creato: string | null = null;
    void scaricaLogo(client, tenantId, c.signal).then((blob) => {
      if (c.signal.aborted || !blob) return;
      creato = URL.createObjectURL(blob);
      setUrl(creato);
    });
    return () => {
      c.abort();
      if (creato) URL.revokeObjectURL(creato);
    };
  }, [client, tenantId, impronta]);
  return url;
}
