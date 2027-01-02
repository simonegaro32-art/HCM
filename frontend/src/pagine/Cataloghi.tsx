// Pagina «Cataloghi» (W-CFG-007, HCM-09 UI-CFG-04): tre schede (qualifiche, tipi di dotazione, prestazioni) a livello
// azienda. Sola lettura per chi non puo scrivere: la scrittura e della Direzione (PER-054); la pagina mostra i pulsanti
// solo alla Direzione e, se il server risponde 403 a una scrittura (mandato parziale), passa subito in sola lettura.
// Nessuna bozza d'esempio (scelta del titolare ancora aperta). Nessun «salvato» prima della risposta del server.
import { NOMI } from "../testi/parole";
import { useCallback, useState } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import type { Esito } from "../cataloghi/api";
import type { ContestoCataloghi } from "../cataloghi/contesto";
import PrestazioniScheda from "../cataloghi/PrestazioniScheda";
import { testoErrore } from "../cataloghi/testi";
import VociScheda from "../cataloghi/VociScheda";

type Scheda = "qualifiche" | "dotazioni" | "prestazioni";

export default function Cataloghi({ client, profilo, sessioneScaduta, fuso }: { client: Client; profilo: Profilo; sessioneScaduta(): void; fuso?: string | undefined }) {
  const [scheda, setScheda] = useState<Scheda>("qualifiche");
  const [negato, setNegato] = useState(false);
  const [annuncio, setAnnuncio] = useState("");
  const puoScrivere = (profilo.role === "direzione" || profilo.role === "amministrativo") && !negato;

  const fallimento = useCallback(
    (e: Exclude<Esito<unknown>, { tipo: "ok" }>) => {
      if (e.tipo === "scaduta") sessioneScaduta();
      if (e.tipo === "negato") setNegato(true);
      return testoErrore(e);
    },
    [sessioneScaduta],
  );
  const annuncia = useCallback((t: string) => setAnnuncio(t), []);

  const ctx: ContestoCataloghi = { client, tenantId: profilo.tenant_id, puoScrivere, ...(fuso ? { fuso } : {}), fallimento, annuncia };
  const voce = (id: Scheda, nome: string) => (
    <button type="button" aria-current={scheda === id ? "page" : undefined} onClick={() => { setScheda(id); setAnnuncio(""); }}>{nome}</button>
  );

  return (
    <section aria-labelledby="titolo-cataloghi">
      <h2 id="titolo-cataloghi">{NOMI.cataloghi}</h2>
      <p>Qualifiche, tipi di dotazione e prestazioni dell'azienda, comuni a tutte le sedi. Il codice di ogni elemento non si cambia; nulla si cancella.</p>
      {!puoScrivere && <p className="messaggio">Sola lettura: i cataloghi li modificano la Direzione e l'Amministrativo con la delega di configurazione su tutte le sedi.</p>}
      <nav className="pagine" aria-label={NOMI.cataloghi}>
        {voce("qualifiche", "Qualifiche")}
        {voce("dotazioni", "Tipi di dotazione")}
        {voce("prestazioni", "Prestazioni")}
      </nav>
      <div role="status" aria-live="polite" className={annuncio ? "messaggio ok" : undefined}>{annuncio}</div>
      {scheda === "qualifiche" && <VociScheda key="qualifiche" ctx={ctx} tipo="qualifiche" />}
      {scheda === "dotazioni" && <VociScheda key="dotazioni" ctx={ctx} tipo="dotazioni" />}
      {scheda === "prestazioni" && <PrestazioniScheda key="prestazioni" ctx={ctx} />}
    </section>
  );
}
