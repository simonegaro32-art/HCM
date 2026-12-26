// Assenze dell'operatore (W-STA-004, CA-STA-004-01, UI-RES-03, DEC-136). Il fatto si registra subito, con un motivo da un elenco
// chiuso e mai il perche clinico o personale. Le visite confermate non cambiano: il server dice quali non si possono piu fare e
// da qui si cercano gli scenari per riorganizzarle.
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import Colpite from "../scenari/Colpite";
import { daOraLocale, quandoSede } from "../trasferimenti/ora";
import { leggiAssenze, registraAssenza, terminaAssenza, type Assenza, type NuovaAssenza, type Problema } from "./api";
import type { ContestoOperatori } from "./contesto";
import { TESTO_RETE } from "./testi";

const MOTIVO: Record<Assenza["reason_code"], string> = {
  assenza_programmata: "Assenza programmata", assenza_imprevista: "Assenza imprevista", altro: "Altro", recupero_mezzo: "Rientro dopo un guasto del veicolo", fine_turno_anticipata: "Turno finito prima, detto dall'operatore",
};
const SCELTE: NuovaAssenza["reason_code"][] = ["assenza_imprevista", "assenza_programmata", "altro"];
const STATO: Record<Assenza["state"], string> = { programmata: "Programmata", in_corso: "In corso", conclusa: "Conclusa", annullata: "Annullata" };

const PER_CODICE: Record<string, string> = {
  periodo_non_valido: "il periodo non è valido: la fine deve essere dopo l'inizio, non nel passato, e non può allungare l'assenza.",
  assenza_non_disponibile: "questa assenza non esiste più. Ricarica l'operatore.",
  transizione_non_valida: "questa assenza è già conclusa o annullata.",
  stato_cambiato: "la situazione è cambiata nel frattempo. Riprova.",
};
function spiega(p: Problema, azione: string): string {
  const t = p.campi.map((c) => PER_CODICE[c.codice]).find(Boolean) ?? PER_CODICE[p.code];
  if (t) return `Errore: ${t}`;
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  if (p.stato === 404) return "Errore: l'operatore non lavora più per questa sede. Torna all'elenco.";
  if (p.stato === 422) return "Errore: controlla il periodo: la fine deve essere dopo l'inizio.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stata eseguita: riprova tra poco.`;
  return `Errore: ${azione} non è riuscita. Riprova.`;
}
const ORA_ASSENTE = "Errore: l'ora scelta non esiste nel fuso della sede (cambio dell'ora legale). Scegli un'altra ora.";

export default function Assenze({ ctx, operatoreId }: { ctx: ContestoOperatori; operatoreId: string }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [voci, setVoci] = useState<Assenza[] | "carico" | { errore: string }>("carico");
  const [motivo, setMotivo] = useState<NuovaAssenza["reason_code"]>("assenza_imprevista");
  const [inizio, setInizio] = useState("");
  const [fine, setFine] = useState("");
  const [fini, setFini] = useState<Record<string, string>>({});
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<{ testo: string; ok?: boolean }>();
  const [colpite, setColpite] = useState<{ id: string; visite: string[] } | undefined>();
  const viva = useRef(true);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const carica = useCallback(async (segnale?: AbortSignal) => {
    const e = await leggiAssenze(client, tenantId, siteId, operatoreId, segnale);
    if (!viva.current || segnale?.aborted) return;
    if (e.tipo === "ok") setVoci(e.dati.items);
    else setVoci({ errore: e.tipo === "rete" ? TESTO_RETE("La lettura delle assenze") : fallimento(e, "La lettura delle assenze", spiega) });
  }, [client, tenantId, siteId, operatoreId, fallimento]);
  useEffect(() => {
    const c = new AbortController();
    void carica(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [carica]);

  async function registra(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setEsito(undefined);
    const da = inizio ? daOraLocale(inizio, fuso) : undefined;
    const a = fine ? daOraLocale(fine, fuso) : undefined;
    if (da?.tipo === "errore" || a?.tipo === "errore") return setEsito({ testo: ORA_ASSENTE });
    if (da && a && a.istante <= da.istante) return setEsito({ testo: "Errore: la fine deve essere dopo l'inizio." });
    setInvio(true);
    setColpite(undefined);
    const e = await registraAssenza(client, tenantId, siteId, operatoreId, { reason_code: motivo, ...(da ? { starts_at: da.iso } : {}), ...(a ? { ends_at: a.iso } : {}) });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setEsito({ testo: e.tipo === "rete" ? TESTO_RETE("La registrazione dell'assenza") : fallimento(e, "La registrazione dell'assenza", spiega) });
    setInizio("");
    setFine("");
    setEsito({ ok: true, testo: `Fatto: assenza registrata dal ${quandoSede(e.dati.starts_at, fuso)}${e.dati.ends_at ? ` al ${quandoSede(e.dati.ends_at, fuso)}` : ", senza una fine nota"}.` });
    setColpite({ id: e.dati.id, visite: e.dati.affected_visit_ids });
    await carica();
  }

  async function termina(x: Assenza, conFine: boolean) {
    if (invio) return;
    setEsito(undefined);
    const a = conFine ? daOraLocale(fini[x.id] ?? "", fuso) : undefined;
    if (a?.tipo === "errore") return setEsito({ testo: a.motivo === "mancante" ? "Errore: scrivi la nuova fine dell'assenza." : ORA_ASSENTE });
    setInvio(true);
    const e = await terminaAssenza(client, tenantId, siteId, operatoreId, x.id, a?.iso);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") { setEsito({ testo: e.tipo === "rete" ? TESTO_RETE("La chiusura dell'assenza") : fallimento(e, "La chiusura dell'assenza", spiega) }); if (e.tipo === "problema" && e.problema.stato === 409) await carica(); return; }
    setFini(({ [x.id]: _tolta, ...resto }) => resto);
    setColpite(undefined);
    setEsito({ ok: true, testo: e.dati.state === "annullata" ? "Fatto: assenza annullata." : conFine ? "Fatto: fine dell'assenza anticipata." : "Fatto: assenza chiusa adesso." });
    await carica();
  }

  return (
    <section className="sezione" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Assenze</h4>
      <form className="modulo" noValidate onSubmit={(ev) => void registra(ev)} aria-labelledby={`${uid}-f`}>
        <h5 id={`${uid}-f`}>Registra un'assenza</h5>
        <p>Durante l'assenza l'operatore non viene proposto per nessuna visita. Le visite già confermate non cambiano da sole. Non scrivere qui motivi di salute o personali.</p>
        <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
        <Selezione id={`${uid}-m`} etichetta="Motivo dell'assenza" valore={motivo} suCambio={(v) => setMotivo(SCELTE.find((x) => x === v) ?? "altro")} opzioni={SCELTE.map((valore) => ({ valore, testo: MOTIVO[valore] }))} />
        <div className="campo">
          <label htmlFor={`${uid}-da`}>Assente dal (facoltativo)</label>
          <input id={`${uid}-da`} type="datetime-local" value={inizio} aria-describedby={`${uid}-da-aiuto`} onChange={(ev) => setInizio(ev.target.value)} />
          <p id={`${uid}-da-aiuto`} className="aiuto">Ora della sede. Se vuoto o già passato, vale da adesso.</p>
        </div>
        <div className="campo">
          <label htmlFor={`${uid}-a`}>Assente fino al (facoltativo)</label>
          <input id={`${uid}-a`} type="datetime-local" value={fine} aria-describedby={`${uid}-a-aiuto`} onChange={(ev) => setFine(ev.target.value)} />
          <p id={`${uid}-a-aiuto`} className="aiuto">Se vuota, l'assenza resta aperta finché non la chiudi.</p>
        </div>
        <div className="azioni"><button type="submit" disabled={invio}>{invio ? "Invio in corso…" : "Registra assenza"}</button></div>
      </form>
      {colpite && <Colpite key={colpite.id} ctx={ctx} visite={colpite.visite} chi="questo operatore" suConfermato={(testo) => { setColpite(undefined); setEsito({ ok: true, testo }); }} suRileggi={(testo) => { setColpite(undefined); setEsito({ testo }); void carica(); }} />}
      {voci === "carico" ? <p role="status">Caricamento delle assenze…</p> : "errore" in voci ? <p role="alert">{voci.errore}</p> : voci.length === 0 ? <p>Nessuna assenza negli ultimi 30 giorni o in programma.</p> : (
        <table>
          <caption>Assenze in programma e degli ultimi 30 giorni. Orari nel fuso della sede.</caption>
          <thead><tr><th scope="col">Motivo</th><th scope="col">Inizio</th><th scope="col">Fine</th><th scope="col">Stato</th><th scope="col">Azioni</th></tr></thead>
          <tbody>{voci.map((x) => (
            <tr key={x.id}>
              <th scope="row" id={`${uid}-r-${x.id}`}>{MOTIVO[x.reason_code]}</th>
              <td className="numeri">{quandoSede(x.starts_at, fuso)}</td>
              <td className="numeri">{x.ends_at ? quandoSede(x.ends_at, fuso) : "Non nota"}{x.ended_early ? " (anticipata)" : ""}</td>
              <td>{STATO[x.state]}</td>
              <td>{x.state === "programmata" || x.state === "in_corso" ? (
                <>
                  <button type="button" disabled={invio} aria-describedby={`${uid}-r-${x.id}`} onClick={() => void termina(x, false)}>{x.state === "programmata" || x.reason_code === "fine_turno_anticipata" ? "Annulla assenza" : "Chiudi assenza adesso"}</button>
                  <div className="campo">
                    <label htmlFor={`${uid}-nf-${x.id}`}>Nuova fine dell'assenza</label>
                    <input id={`${uid}-nf-${x.id}`} type="datetime-local" aria-describedby={`${uid}-r-${x.id}`} value={fini[x.id] ?? ""} onChange={(ev) => setFini((f) => ({ ...f, [x.id]: ev.target.value }))} />
                  </div>
                  <button type="button" disabled={invio} aria-describedby={`${uid}-r-${x.id}`} onClick={() => void termina(x, true)}>Anticipa la fine</button>
                </>
              ) : "Nessuna"}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </section>
  );
}
