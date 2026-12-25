// Chi altro sta modificando la stessa visita o richiesta (W-HUB-011, UI-VIS-04). Solo un'informazione: non blocca nessuno e, se
// la lettura non riesce, non disturba. Il segnale si rinnova ogni 30 secondi e scade da solo dopo 90.
import { useEffect, useState } from "react";
import { oraSede } from "../richieste/pianModello";
import { segnalaPresenza, type Altro, type Luogo } from "./api";

export const RINNOVO_MS = 30_000;

export default function Presenza({ luogo, fuso, tipo, id }: { luogo: Luogo; fuso: string; tipo: "visita" | "richiesta"; id: string }) {
  const { client, tenantId, siteId } = luogo;
  const [altri, setAltri] = useState<Altro[]>([]);
  useEffect(() => {
    let viva = true;
    const l = { client, tenantId, siteId };
    const segnala = () => void segnalaPresenza(l, tipo, id, "apri").then((e) => { if (viva) setAltri(e.tipo === "ok" ? e.dati.others : []); }, () => undefined);
    segnala();
    const t = setInterval(segnala, RINNOVO_MS);
    return () => { viva = false; clearInterval(t); void segnalaPresenza(l, tipo, id, "chiudi").catch(() => undefined); };
  }, [client, tenantId, siteId, tipo, id]);
  if (altri.length === 0) return null;
  return (
    <p role="status" className="messaggio attenzione">
      Attenzione: {altri.map((a) => `${a.display_name} (dalle ${oraSede(a.opened_at, fuso)})`).join(", ")} {altri.length === 1 ? "sta lavorando" : "stanno lavorando"} sulla stessa {tipo}. Potete continuare entrambi: vale la prima conferma, l'altra viene ricontrollata.
    </p>
  );
}
