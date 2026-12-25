// Modifica assistita di UNA visita e assegnazione a mano di UNA occorrenza (W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-030,
// UI-VIS-02/03, UI-PR-02). Chi la usa: l'Amministrativo alla scrivania, spesso al telefono col paziente. Azione primaria:
// prima «Calcola l'anteprima», poi «Conferma». L'anteprima mostra prima e dopo, che cosa non va, chi e che cosa e libero.
// Nessuna regola si puo forzare: senza un'anteprima fattibile il modulo di conferma non c'e. Se i campi cambiano dopo
// l'anteprima, la conferma sparisce finche non la si ricalcola. Una Idempotency-Key per invio, riusata nei retry.
import { useEffect, useId, useRef, useState } from "react";
import { elencoVoci } from "../cataloghi/api";
import { Messaggio, Selezione } from "../componenti/moduli";
import type { Nomi } from "../conflitti/api";
import { TIPO_RIMEDIO } from "../conflitti/testi";
import { creaGestoreChiave, canonico } from "./api";
import { CampoR, ErroreCampo } from "./campi";
import type { ContestoRichieste } from "./contesto";
import { chiediAnteprima, confermaModifica, type Anteprima, type CorpoModifica, type EsitoModifica, type MotivoModifica } from "./modApi";
import { aOraLocale } from "./modello";
import { bozzaDa, corpoAnteprima, minuti, riporta, squadraToccata, stessoAccordo, daSalvare, daRiprendere, type Bersaglio, type BozzaModifica, type Errori } from "./modModello";
import { AVVISO_ANTEPRIMA, CAMPO, GIA_CONFERMATA, MOTIVI, TESTO_INCERTO, testoBlocco, testoErroreModifica } from "./modTesti";
import type { Cambio } from "./pianApi";
import { erroreVerifica, intervallo, oraSede, stessoGiro, verificaVuota, type BozzaVerifica } from "./pianModello";
import { CANALI, ESITI } from "./pianTesti";
import { TESTO_RETE } from "./testi";
import { elencoBozze, leggiBozza, leggiVisita, type BozzaDettaglio } from "../hub/api";
import Presenza from "../hub/Presenza";
import StatoBozza from "../hub/StatoBozza";
import { useBozza } from "../hub/useBozza";
import { daOraLocale, quandoSede } from "../trasferimenti/ora";

export interface PropsModifica {
  ctx: Pick<ContestoRichieste, "client" | "tenantId" | "siteId" | "fuso" | "fallimento">;
  bersaglio: Bersaglio;
  /** Punto di partenza: un rimedio per una visita, lo slot scelto per un'occorrenza (obbligatorio). */
  da?: Cambio | undefined;
  /** Apre gia con il domicilio di oggi del paziente. */
  domicilio?: boolean | undefined;
  /** Che cosa si modifica, per il titolo (data e prestazione, mai il nome del paziente). */
  etichetta: string;
  nomi: Nomi;
  suConfermata(e: EsitoModifica): void;
  /** `rileggi`: la conferma potrebbe essere arrivata (o lo e gia): la pagina rilegga i dati dal server. */
  suChiudi(rileggi: boolean): void;
  suInvio?(attivo: boolean): void;
  /** La pagina ha un'altra operazione in corso che chiuderebbe questo pannello: la conferma aspetta. */
  bloccata?: boolean;
  /** Versione della visita che la pagina ha letto (serve alla bozza); se manca si legge qui. */
  versione?: number | undefined;
  /** Bozza personale da riprendere subito (arrivo dalla pagina «Bozze»). */
  riprendi?: string | undefined;
}

/** Un'approvazione per ogni cambio mostrato, anche se lo stesso veicolo torna due volte nel turno. */
const chiaveCambio = (c: Anteprima["vehicle_changes"][number]) => `${c.operator_id}:${c.other_vehicle_id}:${c.other_departure}`;
/** Che cosa ha accettato il paziente: se cambia, serve una verifica nuova. */
const accordoDi = (a: Anteprima) => `${a.proposed?.proposed_start ?? ""}|${a.proposed?.duration_s ?? ""}|${String(a.changed_fields.includes("address"))}`;

export default function Modifica({ ctx, bersaglio, da, domicilio, etichetta, nomi, suConfermata, suChiudi, suInvio, bloccata, versione, riprendi }: PropsModifica) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const visita = "visitId" in bersaglio;
  const [base, setBase] = useState<Cambio | null>(visita ? null : (da ?? null));
  const [bozza, setBozza] = useState<BozzaModifica | null>(null);
  const [p, setP] = useState<Anteprima | null>(null);
  /** I campi sono cambiati dopo l'ultima anteprima: quello che si vede non e piu confermabile. */
  const [vecchia, setVecchia] = useState(false);
  const [liberi, setLiberi] = useState<{ veicoli: string[]; operatori: Record<string, string[]>; guida: string[] }>({ veicoli: [], operatori: {}, guida: [] });
  const [occupato, setOccupato] = useState<"anteprima" | "conferma" | null>("anteprima");
  const [errore, setErrore] = useState<string | undefined>();
  const [violazioni, setViolazioni] = useState<string[]>([]);
  const [errori, setErrori] = useState<Errori>({});
  const [motivo, setMotivo] = useState<MotivoModifica | "">("");
  const [verifica, setVerifica] = useState<BozzaVerifica>(verificaVuota);
  const [approvati, setApprovati] = useState<ReadonlySet<string>>(new Set());
  const [errConferma, setErrConferma] = useState<{ motivo?: string | undefined; verifica?: string | undefined; mezzi?: string | undefined }>({});
  const [attrezzature, setAttrezzature] = useState<Record<string, string>>({});
  /** Conferma inviata senza risposta certa: campi bloccati, si puo solo ripetere lo stesso invio o chiudere rileggendo. */
  const [incerto, setIncerto] = useState(false);
  const [cambiata, setCambiata] = useState(false);
  const daRileggere = useRef(false);
  const verificaPer = useRef<string | null>(null);
  const origine = useRef(document.activeElement);
  const calcolaRef = useRef<HTMLButtonElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  const chiavi = useRef(creaGestoreChiave());
  const viva = useRef(true);
  const giro = useRef(0);
  const titolo = useRef<HTMLHeadingElement>(null);
  const titoloEsito = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current?.(false); }; }, []);

  // Bozza personale (W-HUB-010), solo per una visita: si salvano i soli campi toccati. Se ce n'e gia una, prima si sceglie
  // se riprenderla o scartarla; fino ad allora non si salva nulla, per non sovrascriverla.
  const salvataggio = useBozza({ client, tenantId, siteId });
  const [trovata, setTrovata] = useState<BozzaDettaglio | null>(null);
  const [salvabile, setSalvabile] = useState(false);
  const [errBozza, setErrBozza] = useState<string | undefined>();
  const versioneBase = useRef<number | null>(versione ?? null);
  const toccata = useRef(false);
  const idVisita = "visitId" in bersaglio ? bersaglio.visitId : null;
  useEffect(() => {
    if (!idVisita) return;
    const c = new AbortController();
    const l = { client, tenantId, siteId };
    void (async () => {
      const [e, v] = await Promise.all([elencoBozze(l, idVisita, c.signal), versioneBase.current === null ? leggiVisita(l, idVisita, c.signal) : null]);
      if (c.signal.aborted) return;
      if (v?.tipo === "ok") versioneBase.current = v.dati.version;
      if (e.tipo !== "ok" || versioneBase.current === null) return setErrBozza("Attenzione: le bozze non sono disponibili adesso. Quello che scrivi qui non viene salvato finché non confermi.");
      const mia = e.dati.items.find((x) => x.id === riprendi) ?? e.dati.items[0];
      if (!mia) return setSalvabile(true);
      const d = await leggiBozza(l, mia.id, c.signal);
      if (c.signal.aborted) return;
      if (d.tipo === "ok") setTrovata(d.dati);
      else setErrBozza("Attenzione: la tua bozza di questa visita non è stata letta. Quello che scrivi qui non viene salvato finché non confermi.");
    })().catch(() => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, idVisita, riprendi]);
  function riprendiBozza(d: BozzaDettaglio) {
    if (!base || !d.visit_change || occupato) return;
    const b = daRiprendere(d.visit_change, bozzaDa(base, fuso));
    salvataggio.riprendi(d);
    setTrovata(null);
    setSalvabile(true);
    if (d.stale) setErrBozza("Attenzione: la visita è cambiata dopo questa bozza. Sono rimaste solo le tue modifiche: controlla l'anteprima prima di confermare.");
    setBozza(b);
    setVecchia(true);
    void calcola(b, base);
  }
  async function scartaBozza(d: BozzaDettaglio) {
    salvataggio.riprendi(d);
    if (!(await salvataggio.elimina())) { if (viva.current) setErrBozza("Errore: la bozza non è stata scartata. Riprova."); return; }
    if (!viva.current) return;
    setTrovata(null);
    salvataggio.riparti();
    setErrBozza(undefined);
    setSalvabile(true);
  }
  // arrivo da «Bozze»: chi ha premuto «Riprendi» ha gia scelto
  const ripresa = useRef(false);
  useEffect(() => {
    if (!riprendi || ripresa.current || trovata?.id !== riprendi || !base || !bozza || occupato) return;
    ripresa.current = true;
    riprendiBozza(trovata);
  });
  const { cambia: salvaDopo } = salvataggio;
  useEffect(() => {
    if (!salvabile || !toccata.current || !idVisita || !bozza || !base || versioneBase.current === null) return;
    salvaDopo({ visit_id: idVisita, base_version: versioneBase.current, visit_change: daSalvare(bozza, bozzaDa(base, fuso)) });
  }, [bozza, base, salvabile, idVisita, fuso, salvaDopo]);

  const spiega = (e: Exclude<Awaited<ReturnType<typeof chiediAnteprima>>, { tipo: "ok" }>, azione: string) => {
    if (e.tipo === "rete") return TESTO_RETE(azione);
    const testo = fallimentoRef.current(e, azione); // 401 e sede non valida li gestisce la pagina
    return e.tipo === "problema" && e.problema.code !== "sede_non_disponibile" && e.problema.code !== "contesto_sede_diverso" ? testoErroreModifica(e.problema, azione) : testo;
  };

  async function calcola(b: BozzaModifica | null, daBase: Cambio | null, iniziale = false) {
    const mio = ++giro.current;
    let corpo;
    if (b && daBase) {
      const c = corpoAnteprima(bersaglio, daBase, b, fuso);
      if (!c.ok) {
        setErrori(c.errori);
        setErrore("Errore: controlla i campi segnati. L'anteprima non è stata calcolata.");
        document.getElementById(`${uid}-${c.errori.inizio ? "ini" : c.errori.minuti ? "min" : "op0"}`)?.focus();
        return;
      }
      corpo = c.corpo;
    } else if (visita) corpo = { visit_id: bersaglio.visitId, use_current_address: domicilio ?? false };
    else return;
    setErrori({});
    setErrore(undefined);
    setViolazioni([]);
    setOccupato("anteprima");
    const e = await chiediAnteprima(client, tenantId, siteId, corpo);
    if (!viva.current || mio !== giro.current) return;
    setOccupato(null);
    if (e.tipo !== "ok") { setErrore(spiega(e, "L'anteprima")); return; }
    const a = e.dati;
    chiavi.current.azzera();
    const accordo = accordoDi(a);
    if (verificaPer.current !== accordo || a.changed_fields.includes("address")) setVerifica(verificaVuota());
    verificaPer.current = accordo;
    setP(a);
    setVecchia(false);
    setApprovati(new Set());
    setErrConferma({});
    if (a.proposed) setLiberi({ veicoli: a.compatible_vehicle_ids, operatori: Object.fromEntries(a.compatible_operators.map((x) => [x.occurrence_role_slot_id, x.operator_ids])), guida: a.driver_ids });
    if (a.current) setBase(a.current);
    if (b && daBase && a.current && !stessoAccordo(daBase, a.current)) {
      setCambiata(true); // un collega l'ha cambiata intanto: non si riporta indietro il suo lavoro
      const unita = riporta(b, daBase, a.current, fuso);
      setBozza(unita);
      // la squadra parte sempre intera: se conteneva un posto che il collega ha cambiato, questa anteprima lo annullerebbe
      if (squadraToccata(b, bozzaDa(daBase, fuso)) && squadraToccata(b, unita)) setVecchia(true);
    } else setCambiata(false);
    if (!b) {
      const partenza = a.current ?? a.proposed;
      if (partenza) setBozza(bozzaDa(partenza, fuso, domicilio));
    }
    if (!iniziale) setTimeout(() => titoloEsito.current?.focus(), 0);
    return a;
  }

  // Prima lettura: una visita parte dal suo accordo; un rimedio o uno slot si applicano subito sopra, sempre in anteprima.
  const avvia = () => {
    if (!visita) {
      if (!da) return;
      const b = bozzaDa(da, fuso);
      setBozza(b);
      void calcola(b, da, true);
      return;
    }
    void calcola(null, null, true).then((a) => {
      if (!a?.current || !da || !viva.current) return;
      const b = bozzaDa(da, fuso);
      setBozza(b);
      setVecchia(true); // quello che si vede non e ancora il rimedio scelto
      void calcola(b, a.current, true);
    });
  };
  useEffect(() => {
    avvia();
    return () => { giro.current += 1; };
    // una sola volta: chi la apre su altro usa una `key` diversa
  }, []);

  const mancanti = p?.missing_equipment.length ?? 0;
  useEffect(() => {
    if (!mancanti) return;
    const c = new AbortController();
    void elencoVoci(client, tenantId, "dotazioni", c.signal).then((e) => { if (!c.signal.aborted && e.tipo === "ok") setAttrezzature(Object.fromEntries(e.dati.map((x) => [x.id, x.label]))); }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, mancanti]);

  const cambia = (parte: Partial<BozzaModifica>) => {
    toccata.current = true;
    setBozza((b) => b && { ...b, ...parte });
    setVecchia(true);
    setErrori({});
  };
  const nomeOp = (id: string) => nomi.operatori[id] ?? "operatore non in elenco";
  const nomeVe = (id: string) => nomi.veicoli[id] ?? "non in elenco";
  /** Le persone o i mezzi liberi, piu quello scelto adesso anche se non lo e. */
  const opzioni = (ids: string[], scelto: string, nome: (id: string) => string) =>
    [...(scelto && !ids.includes(scelto) ? [{ valore: scelto, testo: `${nome(scelto)} (non libero o non adatto)` }] : []), ...ids.map((x) => ({ valore: x, testo: nome(x) }))];

  function usa(c: Cambio) {
    if (occupato || !base) return;
    const b = bozzaDa(c, fuso, bozza?.domicilio);
    toccata.current = true;
    setBozza(b);
    setVecchia(true);
    void calcola(b, base);
  }

  const confermabile = !!p?.id && !!p.digest && !vecchia;
  async function conferma() {
    if (occupato || bloccata || !p?.id || !p.digest || vecchia) return;
    const err: typeof errConferma = {};
    if (visita && !motivo) err.motivo = "Scegli il motivo della modifica.";
    const ev = p.patient_verification_required ? erroreVerifica(verifica, fuso, Date.now()) : undefined;
    if (ev) err.verifica = verifica.esito && verifica.esito !== "accettato" ? "Il paziente non ha accettato: la modifica non si può confermare." : ev;
    if (p.vehicle_changes.some((c) => !approvati.has(chiaveCambio(c)))) err.mezzi = "Approva ogni cambio di veicolo, oppure scegli lo stesso veicolo.";
    setErrConferma(err);
    if (Object.keys(err).length) {
      setErrore("Errore: controlla i campi segnati. Nessuna conferma è stata inviata.");
      document.getElementById(`${uid}-${err.motivo ? "mot" : err.mezzi ? "mz0" : !verifica.canale ? "can" : verifica.esito !== "accettato" ? "esi" : "qua"}`)?.focus();
      return;
    }
    const o = p.patient_verification_required ? daOraLocale(verifica.quando, fuso) : undefined;
    const corpo: CorpoModifica = {
      reason_code: visita && motivo ? motivo : null,
      patient_verification: o?.tipo === "ok" && verifica.canale && verifica.esito ? { occurrence_id: p.occurrence_id, channel: verifica.canale, outcome: verifica.esito, declared_at: o.iso } : null,
      approved_vehicle_changes: p.vehicle_changes
        .filter((c, i, tutti) => tutti.findIndex((x) => x.operator_id === c.operator_id && x.other_vehicle_id === c.other_vehicle_id) === i)
        .map((c) => ({ operator_id: c.operator_id, other_vehicle_id: c.other_vehicle_id })),
    };
    const chiave = chiavi.current.per({ proposta: p.id, digest: p.digest, corpo: canonico(corpo) });
    setErrore(undefined);
    setViolazioni([]);
    setOccupato("conferma");
    suInvio?.(true);
    const e = await confermaModifica(client, tenantId, siteId, p.id, p.digest, corpo, chiave);
    if (e.tipo === "ok") { suInvio?.(false); void salvataggio.elimina(); return suConfermata(e.dati); } // sempre, anche se questo pannello non c'e piu
    if (!viva.current) { if (e.tipo === "scaduta") fallimentoRef.current(e, "La conferma"); return; }
    setOccupato(null);
    // Rete persa o errore del server: puo essere stata salvata. Resta tutto bloccato, il nuovo invio usa la stessa chiave.
    // Dopo un invio incerto, un rifiuto che arriva prima della ricevuta (sessione, permesso, risorse occupate) non dice nulla del primo.
    const nonProva = e.tipo === "scaduta" || (e.tipo === "problema" && (e.problema.stato === 403 || e.problema.code === "conflitto_concorrente"));
    if (e.tipo === "rete" || (e.tipo === "problema" && e.problema.stato >= 500) || (incerto && nonProva)) {
      if (e.tipo === "scaduta") fallimentoRef.current(e, "La conferma");
      setIncerto(true);
      daRileggere.current = true;
      return setErrore(TESTO_INCERTO);
    }
    suInvio?.(false);
    setIncerto(false);
    daRileggere.current = e.tipo === "problema" && GIA_CONFERMATA.has(e.problema.code);
    setErrore(spiega(e, "La conferma"));
    if (e.tipo === "problema") {
      setViolazioni((e.problema.violazioni ?? []).map((v) => v.codice));
      // chi legge deve ricalcolare: la stessa anteprima verrebbe rifiutata ancora
      if (e.problema.stato === 412 || (e.problema.stato === 409 && e.problema.code !== "conflitto_concorrente")) {
        setVecchia(true);
        setTimeout(() => calcolaRef.current?.focus(), 0);
      } else if (e.problema.campi.some((c) => c.codice.startsWith("verifica_paziente")) || e.problema.code.startsWith("verifica_paziente")) {
        setErrConferma({ verifica: "Il server non ha accettato questa verifica: controlla quando hai sentito il paziente." });
        setTimeout(() => document.getElementById(`${uid}-qua`)?.focus(), 0);
      }
    }
  }

  const posti = bozza ? Object.keys(bozza.operatori) : [];
  const nomePosto = (i: number) => (posti.length > 1 ? `Operatore, posto ${i + 1}` : "Operatore");
  const righe: [string, (c: Cambio) => string][] = [
    ["Visita", (c) => intervallo(c, fuso)],
    ["Durata", (c) => `${minuti(c)} min`],
    ["Partenza e rientro in sede", (c) => `${oraSede(c.planned_departure, fuso)}–${oraSede(c.planned_return, fuso)}`],
    ["Giro", (c) => stessoGiro(c, fuso) ?? "Un'uscita solo per questa visita"],
    ["Veicolo", (c) => nomeVe(c.vehicle_id)],
    ["Operatori", (c) => c.assignments.map((a) => `${nomeOp(a.operator_id)} (${a.member_role})`).join(", ")],
  ];
  const fermo = occupato !== null || incerto;
  const cambiaVerifica = (parte: Partial<BozzaVerifica>) => { setVerifica((x) => ({ ...x, ...parte })); setErrConferma((x) => ({ ...x, verifica: undefined })); };
  const senzaNome = !!p?.proposed && (!nomi.veicoli[p.proposed.vehicle_id] || p.proposed.assignments.some((a) => !nomi.operatori[a.operator_id]));
  function chiudi() {
    suChiudi(daRileggere.current);
    const da = origine.current;
    setTimeout(() => { if (da instanceof HTMLElement && da.isConnected) da.focus(); }, 0);
  }
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`} tabIndex={-1} ref={titolo}>{visita ? "Modifica della visita" : "Assegnazione a mano"}: {etichetta}</h4>
      <div className="azioni sezione"><button type="button" onClick={chiudi} disabled={occupato === "conferma"}>{incerto || daRileggere.current ? "Chiudi e rileggi" : "Chiudi senza cambiare"}</button></div>
      <Messaggio testo={errore} />
      {violazioni.length > 0 && <ul>{violazioni.map((v) => <li key={v}>{testoBlocco(v)}</li>)}</ul>}
      {cambiata && <p role="status" className="messaggio attenzione">Attenzione: qualcun altro ha cambiato questa visita mentre la modificavi. Controlla «Adesso» e «Dopo»: sono rimaste solo le tue modifiche.</p>}
      {idVisita && <Presenza luogo={{ client, tenantId, siteId }} fuso={fuso} tipo="visita" id={idVisita} />}
      {trovata && bozza && !(riprendi === trovata.id && !ripresa.current) && (
        <div className="messaggio attenzione" role="group" aria-label="Bozza da riprendere">
          <p>Hai una bozza di questa modifica, salvata il {quandoSede(trovata.updated_at, fuso)}{trovata.stale ? ". Attenzione: dopo la bozza la visita è cambiata" : ""}. Finché non scegli, quello che scrivi non viene salvato.</p>
          <div className="azioni">
            <button type="button" disabled={fermo} onClick={() => riprendiBozza(trovata)}>Riprendi la bozza</button>
            <button type="button" disabled={fermo} onClick={() => void scartaBozza(trovata)}>Scarta la bozza</button>
          </div>
        </div>
      )}
      {errBozza && <p role="status" className="messaggio attenzione">{errBozza}</p>}
      <StatoBozza stato={salvataggio.stato} fuso={fuso} />
      {!bozza && fermo && <p role="status">Lettura della visita in corso…</p>}
      {!bozza && !fermo && <div className="azioni sezione"><button type="button" onClick={avvia}>Riprova</button></div>}

      {bozza && (
        <form className="modulo modulo-largo" aria-labelledby={`${uid}-c`} noValidate onSubmit={(ev) => { ev.preventDefault(); if (!fermo) void calcola(bozza, base); }}>
          <h5 id={`${uid}-c`}>Che cosa cambiare</h5>
          <fieldset disabled={fermo} className="filtri">
            <legend>Visita e squadra</legend>
            <CampoR id={`${uid}-ini`} etichetta="Inizio" tipo="datetime-local" valore={bozza.inizio} errore={errori.inizio} suCambio={(v) => cambia({ inizio: v })}
              aiuto={p ? `Ora della sede, a quarti d'ora. Disponibilità: ${oraSede(p.window_start, fuso)}–${oraSede(p.window_end, fuso)}.` : "Ora della sede, a quarti d'ora."} />
            {visita && <CampoR id={`${uid}-min`} etichetta="Durata in minuti" numerico valore={bozza.minuti} errore={errori.minuti} suCambio={(v) => cambia({ minuti: v })} />}
            <Selezione id={`${uid}-ve`} etichetta="Veicolo" valore={bozza.veicolo} suCambio={(v) => cambia({ veicolo: v })} opzioni={opzioni(liberi.veicoli, bozza.veicolo, nomeVe)} />
            {posti.map((k, i) => (
              <Selezione key={k} id={`${uid}-op${i}`} etichetta={nomePosto(i)} valore={bozza.operatori[k]!} suCambio={(v) => cambia({ operatori: { ...bozza.operatori, [k]: v } })}
                opzioni={opzioni(liberi.operatori[k] ?? [], bozza.operatori[k]!, nomeOp)} errore={i === 0 ? errori.operatori : undefined} />
            ))}
            {posti.length > 1 && <Selezione id={`${uid}-gu`} etichetta="Chi guida" valore={bozza.conducente} suCambio={(v) => cambia({ conducente: v })}
              opzioni={posti.map((k) => ({ valore: k, testo: `${nomeOp(bozza.operatori[k]!)}${liberi.guida.includes(bozza.operatori[k]!) ? "" : " (non abilitato alla guida)"}` }))} />}
          </fieldset>
          <p className="aiuto">Negli elenchi trovi chi è libero e adatto nell'orario dell'ultima anteprima.</p>
          {p?.address_changed && (
            <div className="campo">
              <p className="messaggio attenzione">Attenzione: il domicilio del paziente è cambiato dopo la conferma. Questa visita vale ancora per il domicilio di prima.</p>
              <input id={`${uid}-dom`} type="checkbox" disabled={fermo} checked={bozza.domicilio} onChange={(ev) => cambia({ domicilio: ev.target.checked })} />
              <label htmlFor={`${uid}-dom`}>Usa il domicilio nuovo per questa visita</label>
            </div>
          )}
          <div className="azioni sezione"><button type="submit" ref={calcolaRef} className={confermabile ? "" : "primaria"} disabled={fermo}>{occupato === "anteprima" ? "Calcolo in corso…" : "Calcola l'anteprima"}</button></div>
        </form>
      )}

      {p && vecchia && occupato !== "anteprima" && <p role="status" className="messaggio attenzione">Attenzione: i dati non corrispondono più all'anteprima. Calcolala di nuovo per poter confermare.</p>}
      {p && !vecchia && (
        <section aria-labelledby={`${uid}-r`}>
          <h5 id={`${uid}-r`} tabIndex={-1} ref={titoloEsito}>{!p.feasible ? "Anteprima: così non si può fare" : p.id ? "Anteprima: si può fare" : "Anteprima: niente da cambiare"}</h5>
          <p className="aiuto">Controllo delle {oraSede(p.as_of, fuso)}, orari nell'ora della sede. {AVVISO_ANTEPRIMA}{p.expires_at ? ` Si può confermare fino alle ${oraSede(p.expires_at, fuso)}.` : ""}</p>
          {senzaNome && <p className="messaggio attenzione">Attenzione: non riesco a leggere il nome di un operatore o di un veicolo di questa anteprima. Aggiorna la pagina prima di confermare.</p>}
          {p.violations.length > 0 && (
            <div className="messaggio errore">
              <p>Che cosa non va:</p>
              <ul>{p.violations.map((v) => <li key={v}>{testoBlocco(v)}</li>)}</ul>
            </div>
          )}
          {p.changed_fields.length > 0 && <p>Cambia: {p.changed_fields.map((c) => CAMPO[c]).join(", ")}.</p>}
          {p.proposed && (
            <table>
              <caption>{p.current ? "La visita adesso e dopo la modifica." : "La visita che nascerebbe con la conferma."}</caption>
              <thead><tr><th scope="col">Dato</th>{p.current && <th scope="col">Adesso</th>}<th scope="col">Dopo</th></tr></thead>
              <tbody>{righe.map(([nome, f]) => {
                const prima = p.current ? f(p.current) : undefined;
                const dopo = f(p.proposed!);
                return <tr key={nome}><th scope="row">{nome}</th>{prima !== undefined && <td>{prima}</td>}<td>{prima !== undefined && prima !== dopo ? <strong>{dopo}</strong> : dopo}</td></tr>;
              })}</tbody>
            </table>
          )}
          {p.expected_start && <p className="messaggio attenzione">Attenzione: la visita comincerà alle {oraSede(p.expected_start, fuso)}, più tardi dell'orario concordato, per un ritardo già accettato dal paziente. Se lo senti, digli questo orario.</p>}
          {p.affected_visit_ids.length > 0 && <p>Si aggiorna anche il giro di {p.affected_visit_ids.length === 1 ? "un'altra visita" : `altre ${p.affected_visit_ids.length} visite`}: orario e squadra restano gli stessi, cambiano solo i tragitti.</p>}
          {mancanti > 0 && <p className="messaggio attenzione">Attenzione: nessuno della squadra ha {mancanti === 1 ? "questa attrezzatura" : "queste attrezzature"}: {p.missing_equipment.map((x) => attrezzature[x] ?? "attrezzatura del catalogo").join(", ")}. Puoi confermare lo stesso, ma va portata.</p>}
          {p.alternatives.length > 0 && (
            <>
              <h6>Alternative possibili</h6>
              <ol className="slot">
                {p.alternatives.map((a, i) => (
                  <li key={`${a.kind}-${i}`}>
                    <strong>{TIPO_RIMEDIO[a.kind]}</strong>
                    <ul><li>{intervallo(a.change, fuso)}</li><li>Veicolo {nomeVe(a.change.vehicle_id)}</li><li>{a.change.assignments.map((x) => nomeOp(x.operator_id)).join(", ")}</li></ul>
                    <button type="button" disabled={fermo} aria-label={`Prova l'alternativa ${i + 1}`} onClick={() => usa(a.change)}>Prova questa</button>
                  </li>
                ))}
              </ol>
            </>
          )}

          {confermabile && (
            <form className="modulo modulo-largo" aria-labelledby={`${uid}-f`} noValidate onSubmit={(ev) => { ev.preventDefault(); void conferma(); }}>
              <h5 id={`${uid}-f`}>Conferma</h5>
              <fieldset disabled={fermo}>
                <legend>{visita ? "Motivo e accordo col paziente" : "Accordo col paziente"}</legend>
                {visita && <Selezione id={`${uid}-mot`} etichetta="Motivo della modifica" valore={motivo} vuota="Scegli il motivo" errore={errConferma.motivo} suCambio={(v) => { setErrore(undefined); setMotivo(MOTIVI.find((m) => m.valore === v)?.valore ?? ""); setErrConferma((x) => ({ ...x, motivo: undefined })); }} opzioni={MOTIVI} />}
                {p.vehicle_changes.map((c, i) => (
                  <div className="campo" key={`${chiaveCambio(c)}-${i}`}>
                    <input id={`${uid}-mz${i}`} type="checkbox" checked={approvati.has(chiaveCambio(c))} {...(errConferma.mezzi ? { "aria-describedby": `${uid}-mze`, "aria-invalid": true } : {})}
                      onChange={(ev) => setApprovati((s) => { const n = new Set(s); if (ev.target.checked) n.add(chiaveCambio(c)); else n.delete(chiaveCambio(c)); return n; })} />
                    <label htmlFor={`${uid}-mz${i}`}>Approvo il cambio di veicolo in sede: {nomeOp(c.operator_id)} nello stesso turno usa anche il veicolo {nomeVe(c.other_vehicle_id)} ({oraSede(c.other_departure, fuso)}–{oraSede(c.other_return, fuso)})</label>
                  </div>
                ))}
                <ErroreCampo id={`${uid}-mze`} testo={errConferma.mezzi} />
                {p.patient_verification_required ? (
                  <div className="filtri">
                    <Selezione id={`${uid}-can`} etichetta="Come hai sentito il paziente" valore={verifica.canale} vuota="Scegli il canale" errore={!verifica.canale ? errConferma.verifica : undefined} suCambio={(v) => cambiaVerifica({ canale: CANALI.find((c) => c.valore === v)?.valore ?? "" })} opzioni={CANALI} />
                    <Selezione id={`${uid}-esi`} etichetta="Risposta del paziente" valore={verifica.esito} vuota="Scegli l'esito" errore={verifica.canale && verifica.esito !== "accettato" ? errConferma.verifica : undefined} suCambio={(v) => cambiaVerifica({ esito: ESITI.find((c) => c.valore === v)?.valore ?? "" })} opzioni={ESITI} />
                    <CampoR id={`${uid}-qua`} etichetta="Quando hai sentito il paziente" tipo="datetime-local" valore={verifica.quando} errore={verifica.canale && verifica.esito === "accettato" ? errConferma.verifica : undefined} suCambio={(v) => cambiaVerifica({ quando: v })} aiuto="Ora della sede; al massimo 72 ore fa, non nel futuro." />
                    <div className="azioni"><button type="button" onClick={() => cambiaVerifica({ quando: aOraLocale(new Date().toISOString(), fuso) })}>Usa l'ora attuale</button></div>
                  </div>
                ) : <p>Orario, durata e domicilio non cambiano: non serve sentire di nuovo il paziente.</p>}
              </fieldset>
              <div className="azioni sezione"><button type="submit" className="primaria" disabled={occupato !== null || bloccata}>{occupato === "conferma" ? "Conferma in corso…" : visita ? "Conferma la modifica" : "Conferma la visita"}</button></div>
              {occupato === "conferma" && <p role="status">Attendi la risposta del server: nulla è ancora cambiato.</p>}
            </form>
          )}
        </section>
      )}
    </section>
  );
}
