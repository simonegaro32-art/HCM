// Area «Piattaforma» (UI-GP-01): accesso SEPARATO da quello delle aziende. Stato e ticket del gestore piattaforma
// non toccano mai quelli dell'hub d'azienda (App.tsx): componente, client e archiviazione (solo memoria) distinti.
import { useCallback, useMemo, useState } from "react";
import AccessoGp from "./AccessoGp";
import AreaGp from "./AreaGp";
import { creaClienteGp, type ClienteGp } from "./api";

export default function Piattaforma({ cliente: dato }: { cliente?: ClienteGp }) {
  const cliente = useMemo(() => dato ?? creaClienteGp(typeof window === "undefined" ? "" : window.location.origin), [dato]);
  const [nome, setNome] = useState<string | null>(null);
  const [avviso, setAvviso] = useState<string | undefined>();

  const sessioneScaduta = useCallback(() => { cliente.dimentica(); setNome(null); setAvviso("Sessione scaduta. Accedi di nuovo."); }, [cliente]);
  const esci = useCallback(async () => {
    // Lo stato locale si pulisce subito; se il server non conferma, il gestore deve saperlo.
    const attesa = cliente.esci();
    setNome(null);
    setAvviso(undefined);
    const r = await attesa;
    if (!r.ok) setAvviso("Uscita non confermata dal server: riprova o chiudi il browser.");
  }, [cliente]);

  if (nome === null) return <AccessoGp cliente={cliente} avviso={avviso} suAccesso={(n) => { setAvviso(undefined); setNome(n); }} />;
  return <AreaGp cliente={cliente} nome={nome} sessioneScaduta={sessioneScaduta} suEsci={() => void esci()} />;
}
