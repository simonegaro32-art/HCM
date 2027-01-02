// Pagina «Checklist» (W-REQ-005, CA-REQ-005-01, HCM-03 BR-EQP-002/003, DEC-85): esiti del giorno con le mancanze
// dichiarate dagli operatori dall'app, la checklist della sede (tipi che tutto il personale controlla ogni giorno) e
// gli extra di un giorno a un singolo operatore. Serve `operativo.risorse.gestire` sulla sede (PER-031): lo decide il
// server; se la lettura da 403 la pagina si chiude e l'hub nasconde la voce. Nessuna quantità, nessun magazzino e
// nessun annullamento automatico: una mancanza è un avviso, la decisione resta dell'Amministrativo.
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { Client } from "../api/client";
import { elencoVoci, type Voce } from "../cataloghi/api";
import { aggiungiExtra, leggiEsiti, leggiStandard, rimuoviExtra, sostituisciStandard, type ChecklistStandard, type EsitiSede, type VoceChecklist } from "../checklist/api";
import { Messaggio, Selezione } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import type { Esito, Problema } from "../operatori/api";

const STATO: Record<VoceChecklist["status"], string> = {
  non_controllato: "Non ancora controllata",
  disponibile: "Disponibile",
  non_disponibile: "Mancante",
};
const ORIGINE: Record<string, string> = {
  standard_operatore: "dotazione dell'operatore",
  standard_sede: "checklist della sede",
  manuale: "extra del giorno",
  visita: "visita del giorno",
};
const PER_CODICE: Record<string, string> = {
  dotazione_non_disponibile: "il tipo di dotazione non è più attivo nei cataloghi. Ricarica la pagina.",
  operatore_non_disponibile: "quel giorno l'operatore non lavora per questa sede.",
  giorno_non_ammesso: "il giorno non è valido: un extra si aggiunge da oggi a 60 giorni avanti; gli esiti si leggono fino a 30 giorni fa.",
  extra_gia_presente: "questo extra c'è già per quell'operatore e quel giorno.",
  extra_non_trovato: "questo extra non c'è più. Abbiamo ricaricato gli esiti.",
};
const giornoIt = (iso: string) => iso.split("-").reverse().join("/");
const oggiSede = (fuso: string) => new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
const ora = (iso: string, fuso: string) => new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(iso));

export default function Checklist({ client, suNegato }: { client: Client; suNegato?: (() => void) | undefined }) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const uid = useId();
  const [negato, setNegato] = useState(false);
  const [giorno, setGiorno] = useState(() => oggiSede(sede.timezone));
  const [esiti, setEsiti] = useState<EsitiSede | "carico" | { errore: string }>("carico");
  const [standard, setStandard] = useState<ChecklistStandard | "carico" | { errore: string }>("carico");
  const [scelti, setScelti] = useState<Set<string>>(new Set());
  const [tipi, setTipi] = useState<Voce[] | "carico" | "errore">("carico");
  const [esito, setEsito] = useState<{ testo: string; ok?: boolean }>();
  const [invio, setInvio] = useState(false);
  const [extraOp, setExtraOp] = useState("");
  const [extraTipo, setExtraTipo] = useState("");
  const viva = useRef(true);
  const suNegatoRef = useRef(suNegato);
  suNegatoRef.current = suNegato;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const fallimento = useCallback((e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string => {
    if (e.tipo === "scaduta") { sessioneScaduta(); return "Sessione scaduta. Accedi di nuovo."; }
    if (e.tipo === "rete") return `Attenzione: server non raggiungibile. ${azione} non è stata eseguita: riprova tra poco.`;
    const p: Problema = e.problema;
    if ((p.stato === 404 && p.code === "sede_non_disponibile") || (p.stato === 409 && p.code === "contesto_sede_diverso")) sedeNonValida(p.stato);
    if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
    const codice = p.campi.map((c) => c.codice).find((c) => PER_CODICE[c]) ?? p.code;
    const noto = PER_CODICE[codice];
    return noto ? `Errore: ${noto}` : `Errore: ${azione} non è riuscita. Riprova.`;
  }, [sessioneScaduta, sedeNonValida]);

  // Il giorno scelto ora: una risposta arrivata per un altro giorno si scarta (niente esiti del giorno vecchio).
  const giornoRef = useRef(giorno);
  giornoRef.current = giorno;
  const caricaEsiti = useCallback(async (g: string, segnale?: AbortSignal) => {
    const e = await leggiEsiti(client, tenantId, sede.id, g, segnale);
    if (!viva.current || segnale?.aborted || g !== giornoRef.current) return;
    if (e.tipo === "ok") return setEsiti(e.dati);
    if (e.tipo === "problema" && e.problema.stato === 403) { setNegato(true); suNegatoRef.current?.(); return; }
    setEsiti({ errore: fallimento(e, "La lettura degli esiti") });
  }, [client, tenantId, sede.id, fallimento]);

  const caricaStandard = useCallback(async (segnale?: AbortSignal) => {
    const e = await leggiStandard(client, tenantId, sede.id, segnale);
    if (!viva.current || segnale?.aborted) return;
    if (e.tipo === "ok") { setStandard(e.dati); setScelti(new Set(e.dati.items.map((v) => v.equipment_type_id))); }
    else setStandard({ errore: fallimento(e, "La lettura della checklist della sede") });
  }, [client, tenantId, sede.id, fallimento]);

  useEffect(() => {
    const c = new AbortController();
    setEsiti("carico");
    void caricaEsiti(giorno, c.signal).catch(() => undefined);
    return () => c.abort();
  }, [caricaEsiti, giorno]);
  useEffect(() => {
    const c = new AbortController();
    void caricaStandard(c.signal).catch(() => undefined);
    void elencoVoci(client, tenantId, "dotazioni", c.signal).then((r) => {
      if (c.signal.aborted) return;
      if (r.tipo === "scaduta") return sessioneScaduta();
      setTipi(r.tipo === "ok" ? r.dati : "errore");
    }).catch(() => undefined);
    return () => c.abort();
  }, [caricaStandard, client, tenantId, sessioneScaduta]);

  async function salvaStandard(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setEsito(undefined);
    setInvio(true);
    const e = await sostituisciStandard(client, tenantId, sede.id, [...scelti]);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      setStandard(e.dati);
      setScelti(new Set(e.dati.items.map((v) => v.equipment_type_id)));
      setEsito({ ok: true, testo: "Fatto: checklist della sede salvata. Vale da oggi per tutto il personale della sede." });
      await caricaEsiti(giorno);
    } else setEsito({ testo: fallimento(e, "Il salvataggio della checklist della sede") });
  }

  async function nuovoExtra(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setEsito(undefined);
    if (!extraOp || !extraTipo) return setEsito({ testo: "Errore: scegli l'operatore e il tipo di dotazione." });
    setInvio(true);
    const e = await aggiungiExtra(client, tenantId, sede.id, { operator_id: extraOp, equipment_type_id: extraTipo, service_date: giorno });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      setExtraTipo("");
      setEsito({ ok: true, testo: `Fatto: extra aggiunto per il ${giornoIt(giorno)}. L'operatore lo vede nella checklist dell'app.` });
      await caricaEsiti(giorno);
    } else setEsito({ testo: fallimento(e, "L'aggiunta dell'extra") });
  }

  async function togliExtra(id: string) {
    if (invio) return;
    setEsito(undefined);
    setInvio(true);
    const e = await rimuoviExtra(client, tenantId, sede.id, id);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") setEsito({ ok: true, testo: "Fatto: extra tolto. Le spunte già date restano nello storico." });
    else setEsito({ testo: fallimento(e, "La rimozione dell'extra") });
    await caricaEsiti(giorno);
  }

  if (negato) {
    return (
      <section aria-labelledby={`${uid}-t`}>
        <h2 id={`${uid}-t`}>Checklist</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di gestire le checklist di questa sede. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const attivi = tipi === "carico" || tipi === "errore" ? [] : tipi.filter((t) => t.active);
  const nomeTipo = (id: string) => (Array.isArray(tipi) ? tipi.find((t) => t.id === id)?.label : undefined);
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`}>Checklist</h2>
      <p>Controllo giornaliero delle attrezzature della sede {sede.name} ({sede.code}). Ogni operatore spunta dall'app quello che ha con sé; una voce segnata come mancante compare qui. Nessuna visita viene annullata da sola: decidi tu cosa fare.</p>
      <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />

      <section className="sezione" aria-labelledby={`${uid}-e`}>
        <h3 id={`${uid}-e`}>Esiti del giorno</h3>
        <div className="campo">
          <label htmlFor={`${uid}-g`}>Giorno</label>
          <input id={`${uid}-g`} type="date" value={giorno} disabled={invio} aria-describedby={`${uid}-g-aiuto`} onChange={(ev) => ev.target.value && setGiorno(ev.target.value)} />
          <p id={`${uid}-g-aiuto`} className="aiuto">Giorno della sede. Gli esiti si leggono fino a 30 giorni fa; gli extra si preparano fino a 60 giorni avanti.</p>
        </div>
        {esiti === "carico" ? (
          <p role="status">Caricamento degli esiti…</p>
        ) : "errore" in esiti ? (
          <p role="alert">{esiti.errore}</p>
        ) : (
          <>
            <p className={esiti.shortages > 0 ? "messaggio attenzione" : undefined} role="status">
              {esiti.shortages > 0 ? `Attenzione: ${esiti.shortages === 1 ? "1 attrezzatura mancante" : `${esiti.shortages} attrezzature mancanti`} il ${giornoIt(esiti.service_date)}.` : `Nessuna attrezzatura segnata come mancante il ${giornoIt(esiti.service_date)}.`}
            </p>
            {esiti.operators.length === 0 ? (
              <p>Quel giorno nessun operatore attivo lavora per questa sede.</p>
            ) : (
              <table>
                <caption>Checklist per operatore il {giornoIt(esiti.service_date)}. Orari nel fuso della sede.</caption>
                <thead><tr><th scope="col">Operatore</th><th scope="col">Attrezzatura</th><th scope="col">Perché c'è</th><th scope="col">Esito</th><th scope="col">Azioni</th></tr></thead>
                <tbody>
                  {esiti.operators.flatMap((o) =>
                    o.items.length === 0
                      ? [<tr key={o.operator_id}><th scope="row">{o.last_name} {o.first_name} ({o.code})</th><td colSpan={4}>Nessuna attrezzatura da controllare</td></tr>]
                      : o.items.map((v, i) => (
                          <tr key={`${o.operator_id}-${v.equipment_type_id}`}>
                            {i === 0 ? <th scope="row" rowSpan={o.items.length}>{o.last_name} {o.first_name} ({o.code})</th> : null}
                            <td>{v.label}</td>
                            <td>{v.origins.map((x) => ORIGINE[x] ?? x).join(", ")}</td>
                            <td>{v.status === "non_disponibile" ? <strong>Mancante</strong> : STATO[v.status]}{v.last_checked_at ? ` (alle ${ora(v.last_checked_at, sede.timezone)})` : ""}</td>
                            <td>{v.extra_id ? <button type="button" disabled={invio} onClick={() => void togliExtra(v.extra_id!)}>Togli extra: {v.label}</button> : null}</td>
                          </tr>
                        )),
                  )}
                </tbody>
              </table>
            )}
            {esiti.operators.length > 0 && (
              <form className="modulo" onSubmit={(ev) => void nuovoExtra(ev)} aria-labelledby={`${uid}-x`}>
                <h4 id={`${uid}-x`}>Aggiungi un extra per il {giornoIt(esiti.service_date)}</h4>
                <p>Un'attrezzatura in più che solo quell'operatore deve controllare quel giorno.</p>
                <Selezione id={`${uid}-xo`} etichetta="Operatore" valore={extraOp} suCambio={setExtraOp} vuota="Scegli l'operatore" opzioni={esiti.operators.map((o) => ({ valore: o.operator_id, testo: `${o.last_name} ${o.first_name} (${o.code})` }))} />
                <Selezione id={`${uid}-xt`} etichetta="Tipo di dotazione" valore={extraTipo} suCambio={setExtraTipo} vuota={tipi === "carico" ? "Caricamento dei tipi…" : "Scegli il tipo"} opzioni={attivi.map((t) => ({ valore: t.id, testo: t.label }))} />
                <div className="azioni"><button type="submit" disabled={invio}>{invio ? "Invio in corso…" : "Aggiungi extra"}</button></div>
              </form>
            )}
          </>
        )}
      </section>

      <section className="sezione" aria-labelledby={`${uid}-s`}>
        <h3 id={`${uid}-s`}>Checklist della sede</h3>
        <p>Le attrezzature che tutto il personale della sede controlla ogni giorno, oltre alla propria dotazione. Le modifiche valgono da oggi; lo storico resta.</p>
        {standard === "carico" || tipi === "carico" ? (
          <p role="status">Caricamento della checklist della sede…</p>
        ) : "errore" in standard ? (
          <p role="alert">{standard.errore}</p>
        ) : tipi === "errore" ? (
          <p role="alert">Errore: i tipi di dotazione non si sono caricati. Ricarica la pagina.</p>
        ) : attivi.length === 0 && standard.items.length === 0 ? (
          <p>Non c'è ancora nessun tipo di dotazione attivo: aggiungilo in «Prestazioni e qualifiche».</p>
        ) : (
          <form className="modulo" onSubmit={(ev) => void salvaStandard(ev)}>
            <fieldset>
              <legend>Attrezzature della checklist della sede</legend>
              {[...attivi, ...standard.items.filter((v) => !v.type_active).map((v) => ({ id: v.equipment_type_id, label: `${nomeTipo(v.equipment_type_id) ?? v.label} (tipo disattivato)` }))].map((t) => (
                <div key={t.id} className="scelta">
                  <input id={`${uid}-s-${t.id}`} type="checkbox" checked={scelti.has(t.id)} onChange={(ev) => setScelti((s) => { const n = new Set(s); if (ev.target.checked) n.add(t.id); else n.delete(t.id); return n; })} />
                  <label htmlFor={`${uid}-s-${t.id}`}>{t.label}</label>
                </div>
              ))}
            </fieldset>
            <div className="azioni"><button type="submit" disabled={invio}>{invio ? "Invio in corso…" : "Salva checklist della sede"}</button></div>
          </form>
        )}
      </section>
    </section>
  );
}
