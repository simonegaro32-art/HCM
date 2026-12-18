// Creazione di un paziente (UI-REQ-01, DEC-90): nome, cognome e telefono obbligatori, domicilio facoltativo. Nessun campo
// clinico, codice fiscale, data di nascita o email. Nessun «creato» prima della risposta del server; l'avviso sugli
// omonimi arriva dalla risposta e non blocca nulla (si vede nel dettaglio che si apre).
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio } from "../componenti/moduli";
import { creaPaziente } from "./api";
import type { ContestoPazienti } from "./contesto";
import CampiDomicilio, { aCorpo, bozzaVuota, CampoP, erroriDaCampi } from "./Domicilio";
import { testoCampo, TESTO_RETE } from "./testi";

export default function Nuovo({ ctx, suTorna, suApri }: { ctx: ContestoPazienti; suTorna(): void; suApri(id: string): void }) {
  const { client, tenantId, siteId, fallimento } = ctx;
  const uid = useId();
  const [nome, setNome] = useState("");
  const [cognome, setCognome] = useState("");
  const [telefono, setTelefono] = useState("");
  const [conDomicilio, setConDomicilio] = useState(false);
  const [dom, setDom] = useState(bozzaVuota);
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [errori, setErrori] = useState<Record<string, string>>({});
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    const err: Record<string, string> = {};
    if (!nome.trim()) err["first_name"] = "Scrivi il nome.";
    if (!cognome.trim()) err["last_name"] = "Scrivi il cognome.";
    if (telefono.trim().length < 3) err["phone"] = "Scrivi il telefono (almeno 3 caratteri).";
    const d = conDomicilio ? aCorpo(dom) : undefined;
    if (d && !d.ok) Object.assign(err, d.errori);
    setErrori(err);
    if (Object.keys(err).length) return setErrore("Errore: controlla i campi segnalati e riprova.");
    setInvio(true);
    setErrore(undefined);
    const e = await creaPaziente(client, tenantId, siteId, { first_name: nome.trim(), last_name: cognome.trim(), phone: telefono.trim(), ...(d?.ok ? { address: d.corpo } : {}) });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") {
      if (e.tipo === "problema" && e.problema.stato === 422) setErrori(erroriDaCampi(e.problema.campi, testoCampo));
      return setErrore(e.tipo === "rete" ? TESTO_RETE("La creazione") : fallimento(e, "La creazione"));
    }
    suApri(e.dati.id);
  }

  return (
    <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby={`${uid}-t`} noValidate>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Nuovo paziente</h3>
      <p>Servono solo nome, cognome e telefono. Il domicilio si può aggiungere anche dopo. Qui non si scrivono dati clinici.</p>
      <Messaggio testo={errore} />
      <CampoP id={`${uid}-nome`} etichetta="Nome" obbligatorio valore={nome} suCambio={setNome} errore={errori["first_name"]} max={100} />
      <CampoP id={`${uid}-cognome`} etichetta="Cognome" obbligatorio valore={cognome} suCambio={setCognome} errore={errori["last_name"]} max={100} />
      <CampoP id={`${uid}-tel`} etichetta="Telefono" tipo="tel" obbligatorio valore={telefono} suCambio={setTelefono} errore={errori["phone"]} max={30} />
      <div className="campo">
        <label><input type="checkbox" checked={conDomicilio} onChange={(ev) => setConDomicilio(ev.target.checked)} /> Aggiungi il domicilio adesso</label>
      </div>
      {conDomicilio && <CampiDomicilio ctx={ctx} valore={dom} suCambio={setDom} errori={errori} disabilitato={invio} />}
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio}>{invio ? "Creazione in corso…" : "Crea paziente"}</button>
        <button type="button" disabled={invio} onClick={suTorna}>Annulla</button>
      </div>
    </form>
  );
}
