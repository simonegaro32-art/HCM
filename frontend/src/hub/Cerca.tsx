// Ricerca nella sede attiva (W-HUB-014, UI-SRCH-01): pazienti, visite, operatori e veicoli che l'accesso consente di vedere.
// Parte solo quando lo chiedi: nessun suggerimento mentre si scrive, cosi un nome digitato non appare per caso.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { CampoR } from "../richieste/campi";
import { quandoSede } from "../trasferimenti/ora";
import { cerca, type Risultati } from "./api";
import { useHub, type Vai } from "./contesto";
import { SENZA_PAZIENTE, STATO_VISITA } from "./testi";

const PRIMI = 10;
const MASSIMI = 50;
const attivo = (s: string) => (s === "attivo" ? "" : " (non attivo)");

export default function Cerca({ client, vai }: { client: Client; vai: Vai }) {
  const ctx = useHub(client);
  const { fuso, fallimento } = ctx;
  const uid = useId();
  const [q, setQ] = useState("");
  const [errQ, setErrQ] = useState<string | undefined>();
  const [errore, setErrore] = useState<string | undefined>();
  const [r, setR] = useState<{ q: string; limite: number; dati: Risultati } | null>(null);
  const [carico, setCarico] = useState(false);
  const giro = useRef(0);
  const viva = useRef(true);
  useEffect(() => { viva.current = true; document.getElementById(`${uid}-q`)?.focus(); return () => { viva.current = false; }; }, [uid]);

  async function esegui(testo: string, limite: number) {
    const mio = ++giro.current;
    setCarico(true);
    setErrore(undefined);
    if (limite === PRIMI) setR(null);
    const e = await cerca(ctx, testo, limite);
    if (!viva.current || mio !== giro.current) return;
    setCarico(false);
    if (e.tipo !== "ok") return setErrore(fallimento(e, "La ricerca"));
    setR({ q: testo, limite, dati: e.dati });
  }
  function invia() {
    const testo = q.trim().replace(/\s+/g, " ");
    if (testo.length < 2) return setErrQ("Scrivi almeno 2 caratteri.");
    if (testo.length > 80 || testo.split(" ").length > 5) return setErrQ("Scrivi al massimo 5 parole.");
    setErrQ(undefined);
    void esegui(testo, PRIMI);
  }
  const d = r?.dati;
  const gruppi: { nome: string; g: { items: unknown[]; has_more: boolean }; voci: ReactNode[] }[] = [];
  if (d?.patients) gruppi.push({ nome: "Pazienti", g: d.patients, voci: d.patients.items.map((p) => <li key={p.id}><button type="button" className="collegamento" onClick={() => vai({ t: "paziente", id: p.id })}>{p.last_name} {p.first_name}</button> {p.phone}</li>) });
  if (d?.visits) gruppi.push({ nome: "Visite", g: d.visits, voci: d.visits.items.map((v) => <li key={v.id}><button type="button" className="collegamento" onClick={() => vai({ t: "visita", id: v.id })}>{quandoSede(v.agreed_start, fuso)}, {v.patient_name ?? SENZA_PAZIENTE}</button> {v.service_name}, {STATO_VISITA[v.confirmation_state].toLowerCase()}</li>) });
  if (d?.operators) gruppi.push({ nome: "Operatori", g: d.operators, voci: d.operators.items.map((o) => <li key={o.id}><button type="button" className="collegamento" onClick={() => vai({ t: "operatore", id: o.id })}>{o.last_name} {o.first_name}</button> {o.code}{attivo(o.status)}</li>) });
  if (d?.vehicles) gruppi.push({ nome: "Veicoli", g: d.vehicles, voci: d.vehicles.items.map((v) => <li key={v.id}><button type="button" className="collegamento" onClick={() => vai({ t: "veicolo", id: v.id })}>{v.code}</button> {v.plate ?? ""}{attivo(v.status)}</li>) });
  const pieni = gruppi.filter((x) => x.g.items.length > 0);
  const altri = gruppi.some((x) => x.g.has_more);
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`}>Cerca</h2>
      <p>Cerca nella sede attiva: pazienti (nome, cognome, telefono), visite, operatori e veicoli (codice o targa).</p>
      <form role="search" aria-label="Ricerca nella sede" className="filtri" noValidate onSubmit={(e) => { e.preventDefault(); invia(); }}>
        <CampoR id={`${uid}-q`} etichetta="Che cosa cerchi" valore={q} errore={errQ} suCambio={(v) => { setQ(v); setErrQ(undefined); }} />
        <div className="azioni"><button type="submit" className="primaria" disabled={carico}>{carico ? "Ricerca in corso…" : "Cerca"}</button></div>
      </form>
      <Messaggio testo={errore} />
      {carico && !r && <p role="status">Ricerca in corso…</p>}
      {r && <p role="status">{pieni.length === 0 ? `Nessun risultato per «${r.q}» in questa sede. Controlla come è scritto o cambia sede.` : `Risultati per «${r.q}» in questa sede.`}</p>}
      {pieni.map((x) => (
        <section key={x.nome} className="sezione" aria-label={x.nome}>
          <h3>{x.nome}</h3>
          <ul>{x.voci}</ul>
          {x.g.has_more && <p className="aiuto">Ce ne sono altri{r!.limite >= MASSIMI ? ": scrivi qualcosa di più preciso" : ""}.</p>}
        </section>
      ))}
      {r && altri && r.limite < MASSIMI && <button type="button" disabled={carico} onClick={() => void esegui(r.q, MASSIMI)}>{carico ? "Caricamento…" : "Mostra più risultati"}</button>}
    </section>
  );
}
