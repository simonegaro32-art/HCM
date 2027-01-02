// Hub web: accesso, shell con azienda e sede sempre visibili, scelta e cambio sede (W-HUB-016, HCM-09 UI-PR-01).
// Il server e autoritativo: la sede diventa attiva solo dopo la risposta di POST /me/context; l'ultima sede non
// si ricorda tra sessioni (nessun localStorage); le bozze stanno solo in memoria; 401 pulisce tutto.
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { elencoSedi, esci, impostaSede, leggiProfilo, type Profilo as DatiProfilo, type Sede } from "./api/accesso";
import { creaArchivioBozze } from "./api/bozze";
import { creaClient, creaClientConSessione, type Client } from "./api/client";
import Accesso from "./componenti/Accesso";
import Lavoro from "./componenti/Lavoro";
import { PagineSezione, Sezioni, type Segnali } from "./componenti/Menu";
import Impostazioni from "./pagine/Impostazioni";
import Profilo from "./pagine/Profilo";
import { vuoleSede, type Chi, type Pagina, type Vista } from "./menu/voci";
import SceltaSede from "./componenti/SceltaSede";
import { ProviderSede, type ContestoSede } from "./contesto/sede";
import { leggiMarchio, type Marchio } from "./marchio/api";
import { useLogoUrl } from "./marchio/useLogo";
import { leggiOnboarding } from "./onboarding/api";
import { leggiCentro, RILETTURA_AVVISI_MS, type Centro } from "./avvisi/api";
import { leggiConversazioni, RILETTURA_CHAT_MS, RILETTURA_MENU_MS } from "./messaggi/api";
import { Messaggio } from "./componenti/moduli";
import { segnaleMessaggi } from "./messaggi/testi";
import { inAttesa, testoDisponibile } from "./messaggi/urgenze";
import { usePresenza, useUrgenze } from "./messaggi/usoUrgenze";
import { elencoConflitti } from "./conflitti/api";
import type { Meta } from "./hub/contesto";
import type { Destinazione } from "./pagine/Onboarding";

// Pagine di amministrazione (UI-ADM-01, 02, 04): pezzi separati del bundle, scaricati solo quando servono.
const GestioneAccount = lazy(() => import("./gestione/GestioneAccount"));
const Permessi = lazy(() => import("./gestione/Permessi"));
const StatistichePagina = lazy(() => import("./pagine/Statistiche"));
const Cataloghi = lazy(() => import("./pagine/Cataloghi"));
const OperatoriPagina = lazy(() => import("./pagine/Operatori"));
const VeicoliPagina = lazy(() => import("./pagine/Veicoli"));
const PazientiPagina = lazy(() => import("./pagine/Pazienti"));
const RichiestePagina = lazy(() => import("./pagine/Richieste"));
const AvvisiPagina = lazy(() => import("./pagine/Avvisi"));
const MessaggiPagina = lazy(() => import("./pagine/Messaggi"));
const AnnunciPagina = lazy(() => import("./pagine/Annunci"));
const ConflittiPagina = lazy(() => import("./pagine/Conflitti"));
const ChecklistPagina = lazy(() => import("./pagine/Checklist"));
const MappaPagina = lazy(() => import("./pagine/Mappa"));
const IndirizziPagina = lazy(() => import("./pagine/Indirizzi"));
const TurniPagina = lazy(() => import("./pagine/Turni"));
const SediPagina = lazy(() => import("./pagine/Sedi"));
const MarchioPagina = lazy(() => import("./pagine/Marchio"));
const FormatiPagina = lazy(() => import("./pagine/Formati"));
const OnboardingPagina = lazy(() => import("./pagine/Onboarding"));

type ContoAvvisi = { daLeggere: number; urgenti: number } | "non_letti" | undefined;
function segnaleAvvisi(a: ContoAvvisi): string {
  if (a === "non_letti") return "non aggiornati";
  return [a?.daLeggere ? `${a.daLeggere} da leggere` : "", a?.urgenti ? `${a.urgenti} ${a.urgenti === 1 ? "urgente" : "urgenti"}` : ""].filter(Boolean).join(", ");
}
/** Da ogni pagina, accanto ad Agenda: la cosa piu grave che aspetta. I numeri per pagina stanno dentro la sezione. */
function segnaleAgenda(a: ContoAvvisi, conflitti: number): string {
  if (a === "non_letti") return "avvisi non aggiornati";
  if (a?.urgenti) return `${a.urgenti} ${a.urgenti === 1 ? "urgente" : "urgenti"}`;
  return conflitti > 0 || a?.daLeggere ? "da sistemare" : "";
}

const TUTTE = "tutte";

type Fase = "verifica" | "accesso" | "lavoro" | "scelta";

const MSG_409 = "La sede attiva non corrisponde più a quella di questa sessione. Scegli di nuovo la sede.";
const MSG_404 = "La sede non è più disponibile per il tuo accesso. Scegli un'altra sede.";

export default function App({ client: dato }: { client?: Client }) {
  const client = useMemo(
    () => dato ?? (typeof window === "undefined" ? creaClient("") : creaClientConSessione(window.location.origin).client),
    [dato],
  );
  const bozze = useRef(creaArchivioBozze()).current;
  const profiloRef = useRef<DatiProfilo | null>(null);
  const [fase, setFase] = useState<Fase>("verifica");
  const [profilo, setProfilo] = useState<DatiProfilo | null>(null);
  const [sedi, setSedi] = useState<Sede[]>([]);
  const [attiva, setAttiva] = useState<Sede | null>(null);
  const [avviso, setAvviso] = useState<string | undefined>();
  const [inCorso, setInCorso] = useState(false);
  const [vista, setVista] = useState<Vista>("inizio");
  const [permessiDi, setPermessiDi] = useState<string | undefined>();
  // Marchio dell'azienda (W-CFG-005): nome e logo nell'intestazione. Solo dal server; se manca, resta il nome di registro.
  const [marchio, setMarchio] = useState<Marchio | null>(null);
  // Configurazione iniziale (W-CFG-010): voce visibile solo se il server risponde e non e completata; al primo accesso
  // si apre da sola. Scompare al completamento (lo dice il server).
  const [onboardingAperto, setOnboardingAperto] = useState(false);
  // Pagine che il server ha negato (403) e per quale sede: la voce di menu si nasconde. TUTTE = non dipende dalla sede.
  const [negate, setNegate] = useState<Partial<Record<Pagina, string>>>({});
  const nega = useCallback((p: Pagina, sede: string) => setNegate((n) => ({ ...n, [p]: sede })), []);
  // Conflitti aperti (W-VIS-001): il numero lo dice il server.
  const [apertiConflitti, setApertiConflitti] = useState<{ sede: string; n: number } | undefined>();
  /** Scheda da aprire arrivando da un'altra pagina (mai nell'indirizzo del browser). */
  const [daAprire, setDaAprire] = useState<{ sede: string; t: Meta["t"]; id: string; bozza?: string | undefined; n: number } | undefined>();
  const aperture = useRef(0); // riaprire la stessa scheda la ricarica
  const [inInvio, setInInvio] = useState(false); // una conferma e in viaggio: cambiando pagina se ne perderebbe l'esito
  // Avvisi di tutte le sedi (W-LIF-006): numero nel menu, riletto da ogni pagina.
  const [avvisi, setAvvisi] = useState<ContoAvvisi>();
  // Messaggi degli operatori nella sede attiva (W-CHT-002): quanti da leggere.
  const [messaggi, setMessaggi] = useState<{ sede: string; n: number | "non_letti" } | undefined>();
  const tenantId = profilo?.tenant_id;
  const logoUrl = useLogoUrl(client, tenantId, marchio?.has_logo ? marchio.logo_sha256 : null);
  // Incrementato a ogni ritorno all'accesso: una risposta arrivata dopo un'uscita o un 401 non aggiorna lo stato.
  const generazione = useRef(0);

  /** Torna all'accesso e pulisce ogni dato: profilo, sede, bozze. */
  const allAccesso = useCallback(
    (messaggio?: string) => {
      generazione.current += 1;
      bozze.svuota();
      profiloRef.current = null;
      setProfilo(null);
      setSedi([]);
      setAttiva(null);
      setInCorso(false);
      setVista("inizio");
      setPermessiDi(undefined);
      setMarchio(null);
      setOnboardingAperto(false);
      setNegate({});
      setInInvio(false);
      setApertiConflitti(undefined);
      setAvvisi(undefined);
      setMessaggi(undefined);
      setDaAprire(undefined);
      setAvviso(messaggio);
      setFase("accesso");
    },
    [bozze],
  );
  const sessioneScaduta = useCallback(() => allAccesso("Sessione scaduta. Accedi di nuovo."), [allAccesso]);

  const iniziaDaProfilo = useCallback(
    async (p: DatiProfilo) => {
      profiloRef.current = p;
      setProfilo(p);
      setSedi(p.sites);
      setAvviso(undefined);
      const gen = generazione.current;
      const nota = p.sites.find((s) => s.id === p.context_site_id);
      if (p.sites.length === 0 || nota) {
        setAttiva(nota ?? null); // senza sedi (es. Operatore) non c'e nulla da scegliere
        setFase("lavoro");
      } else if (p.sites.length === 1) {
        const unica = p.sites[0]!;
        const r = await impostaSede(client, unica.id);
        if (gen !== generazione.current) return;
        if (r.tipo === "ok") {
          setAttiva(unica);
          setFase("lavoro");
        } else if (r.tipo === "non_autenticato") {
          sessioneScaduta();
        } else {
          setAttiva(null);
          setAvviso("Non è stato possibile attivare la sede. Confermala qui sotto.");
          setFase("scelta");
        }
      } else {
        setAttiva(null);
        setFase("scelta");
      }
    },
    [client, sessioneScaduta],
  );

  const dopoAccesso = useCallback(async () => {
    setFase("verifica");
    const r = await leggiProfilo(client);
    if (r.tipo === "ok") await iniziaDaProfilo(r.profilo);
    else allAccesso(r.tipo === "errore" ? "Errore: impossibile leggere il profilo. Riprova ad accedere." : undefined);
  }, [client, iniziaDaProfilo, allAccesso]);

  // Sessione gia aperta (ricarica della pagina): il profilo dice anche il contesto di sede della sessione.
  useEffect(() => {
    const c = new AbortController();
    void leggiProfilo(client, c.signal).then(async (r) => {
      if (r.tipo === "annullata") return;
      if (r.tipo === "ok") await iniziaDaProfilo(r.profilo);
      else allAccesso(r.tipo === "errore" ? "Attenzione: server non raggiungibile. Riprova tra poco." : undefined);
    });
    return () => c.abort();
  }, [client, iniziaDaProfilo, allAccesso]);

  // Dopo l'accesso si legge il marchio dell'azienda; un errore non disturba (resta il nome di registro).
  useEffect(() => {
    if (!tenantId) return;
    const c = new AbortController();
    void leggiMarchio(client, tenantId, c.signal).then((e) => {
      if (!c.signal.aborted && e.tipo === "ok") setMarchio(e.dati);
    });
    return () => c.abort();
  }, [client, tenantId]);
  const marchioAggiornato = useCallback((m: Marchio) => setMarchio(m), []);

  // Dopo l'accesso di D o A si chiede lo stato dell'onboarding: se non e completato si apre il wizard (HCM-02
  // REQ-CFG-010, «al primo accesso»). 403 o errore: nessuna voce (decide il server).
  const ruolo = profilo?.role;
  useEffect(() => {
    if (!tenantId || (ruolo !== "direzione" && ruolo !== "amministrativo")) return;
    const c = new AbortController();
    void leggiOnboarding(client, tenantId, c.signal).then((e) => {
      if (c.signal.aborted || e.tipo !== "ok" || e.dati.completed) return;
      setOnboardingAperto(true);
      setVista((v) => (v === "inizio" ? "onboarding" : v));
    });
    return () => c.abort();
  }, [client, tenantId, ruolo]);
  // Numero dei conflitti aperti: riletto al cambio di sede e di pagina; un errore non disturba (la voce resta senza numero).
  const sedeAttiva = attiva?.id;
  useEffect(() => {
    if (!tenantId || !sedeAttiva || fase !== "lavoro" || vista === "conflitti" || negate.conflitti === sedeAttiva || (ruolo !== "direzione" && ruolo !== "amministrativo")) return;
    const c = new AbortController();
    void elencoConflitti(client, tenantId, sedeAttiva, { stato: "aperto" }, { limite: 1, segnale: c.signal }).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") {
        setApertiConflitti({ sede: sedeAttiva, n: e.dati.aperti });
      } else {
        setApertiConflitti(undefined);
        if (e.tipo === "problema" && e.problema.stato === 403) nega("conflitti", sedeAttiva);
      }
    }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, sedeAttiva, ruolo, vista, fase, negate.conflitti, nega]);
  const contaAvvisi = useCallback((c: Centro) => setAvvisi({ daLeggere: c.unread_count, urgenti: c.urgent_count }), []);
  useEffect(() => {
    if (!tenantId || negate.avvisi || vista === "avvisi" || (ruolo !== "direzione" && ruolo !== "amministrativo")) return; // la pagina conta da sé
    const c = new AbortController();
    const leggi = () => void leggiCentro(client, tenantId, { stato: "aperto", gravita: "urgente", daLeggere: true }, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") return contaAvvisi(e.dati);
      if (e.tipo === "scaduta") return sessioneScaduta();
      setAvvisi("non_letti"); // un numero vecchio, o nessun numero, direbbe che va tutto bene
      if (e.tipo === "problema" && e.problema.stato === 403) nega("avvisi", TUTTE);
    }, () => undefined);
    leggi();
    const t = setInterval(leggi, RILETTURA_AVVISI_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [client, tenantId, ruolo, vista, negate.avvisi, nega, contaAvvisi, sessioneScaduta]);
  useEffect(() => {
    if (!tenantId || !sedeAttiva || fase !== "lavoro" || vista === "messaggi" || negate.messaggi === sedeAttiva || (ruolo !== "direzione" && ruolo !== "amministrativo")) return; // la pagina conta da sé
    const c = new AbortController();
    const leggi = () => void leggiConversazioni({ client, tenantId, siteId: sedeAttiva }, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") return setMessaggi({ sede: sedeAttiva, n: e.dati.unread_count });
      if (e.tipo === "scaduta") return sessioneScaduta();
      setMessaggi({ sede: sedeAttiva, n: "non_letti" });
      if (e.tipo === "problema" && e.problema.stato === 403) nega("messaggi", sedeAttiva);
    }, () => undefined);
    leggi();
    const t = setInterval(leggi, RILETTURA_MENU_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [client, tenantId, sedeAttiva, ruolo, vista, fase, negate.messaggi, nega, sessioneScaduta]);
  // Urgenze e disponibilità (W-CHT-004, W-CHT-006): da ogni pagina, finché c'è una sede di lavoro.
  const ufficio = useMemo(() => (tenantId && sedeAttiva && fase === "lavoro" && (ruolo === "direzione" || ruolo === "amministrativo") ? { client, tenantId, siteId: sedeAttiva } : null), [client, tenantId, sedeAttiva, fase, ruolo]);
  const { urgenze, nonLette: urgenzeNonLette, rileggi: rileggiUrgenze } = useUrgenze(ufficio, vista === "messaggi" ? RILETTURA_CHAT_MS : RILETTURA_MENU_MS, sessioneScaduta);
  const presenza = usePresenza(ufficio, sessioneScaduta, rileggiUrgenze);
  const passate = urgenze?.items.filter((u) => u.passed_to_me).length ?? 0;
  const vaiDaOnboarding = useCallback((d: Destinazione) => { setDaAprire(undefined); setVista(d); }, []);
  const onboardingCompletato = useCallback(() => {
    setOnboardingAperto(false);
    setVista("inizio");
  }, []);

  /** 409/404 su una rotta di sede: nessuna sede attiva, si torna alla scelta e si riallinea l'elenco. */
  const sedeNonValida = useCallback(
    (codice: 404 | 409) => {
      setAttiva(null);
      setInInvio(false);
      setAvviso(codice === 409 ? MSG_409 : MSG_404);
      setFase("scelta");
      const p = profiloRef.current;
      if (p) {
        const gen = generazione.current;
        void elencoSedi(client, p.tenant_id).then((r) => {
          if (gen !== generazione.current) return;
          if (r.tipo === "ok") setSedi(r.sedi);
          else if (r.tipo === "non_autenticato") sessioneScaduta();
        });
      }
    },
    [client, sessioneScaduta],
  );

  /** Dopo una creazione o modifica di sede: si rilegge l'elenco del server (anche la sede attiva, se e cambiata). */
  const sediCambiate = useCallback(() => {
    const p = profiloRef.current;
    if (!p) return;
    const gen = generazione.current;
    void elencoSedi(client, p.tenant_id).then((r) => {
      if (gen !== generazione.current) return;
      if (r.tipo === "non_autenticato") return sessioneScaduta();
      if (r.tipo !== "ok") return;
      setSedi(r.sedi);
      setAttiva((a) => (a ? (r.sedi.find((s) => s.id === a.id) ?? a) : a));
    });
  }, [client, sessioneScaduta]);

  /** True solo quando il server ha confermato la sede. */
  async function confermaSede(sede: Sede): Promise<boolean> {
    if (attiva?.id === sede.id) {
      setFase("lavoro");
      return true;
    }
    const gen = generazione.current;
    setInCorso(true);
    setAttiva(null); // i dati della sede precedente si chiudono subito, non dopo la risposta
    const r = await impostaSede(client, sede.id);
    if (gen !== generazione.current) return false;
    if (r.tipo === "ok") {
      setAttiva(sedi.find((s) => s.id === r.siteId) ?? sede);
      setAvviso(undefined);
      setFase("lavoro");
      setInCorso(false);
      return true;
    }
    if (r.tipo === "non_autenticato") {
      sessioneScaduta();
      return false;
    }
    setAvviso(
      r.tipo === "vietato"
        ? "Il tuo accesso non consente di cambiare sede."
        : r.tipo === "non_trovata"
          ? "La sede scelta non è disponibile per il tuo accesso. Scegline un'altra."
          : "Errore: cambio sede non riuscito. Riprova.",
    );
    // Il server decide il contesto reale: lo rileggo invece di supporlo.
    const p = await leggiProfilo(client);
    if (gen !== generazione.current) return false;
    if (p.tipo === "non_autenticato") {
      sessioneScaduta();
      return false;
    }
    if (p.tipo === "ok") {
      profiloRef.current = p.profilo;
      setSedi(p.profilo.sites);
      setAttiva(p.profilo.sites.find((s) => s.id === p.profilo.context_site_id) ?? null);
    }
    setInCorso(false);
    return false;
  }

  async function uscita() {
    // Lo stato locale (bozze comprese) si pulisce subito; se il server non conferma, l'utente deve saperlo.
    const attesa = esci(client);
    allAccesso();
    const r = await attesa;
    if (!r.ok) setAvviso("Uscita non confermata dal server: riprova o chiudi il browser.");
  }

  const contesto = useMemo<ContestoSede | null>(() => {
    if (!profilo || !attiva) return null;
    const chiave = { tenantId: profilo.tenant_id, accountId: profilo.account_id, siteId: attiva.id };
    return {
      tenantId: profilo.tenant_id,
      accountId: profilo.account_id,
      sede: attiva,
      leggiBozza: (nome) => bozze.leggi(chiave, nome),
      scriviBozza: (nome, valore) => bozze.scrivi(chiave, nome, valore),
      sessioneScaduta,
      sedeNonValida,
    };
  }, [profilo, attiva, bozze, sessioneScaduta, sedeNonValida]);

  if (fase === "verifica") return <p className="contenuto" role="status">Verifica dell'accesso…</p>;
  if (fase === "accesso" || !profilo) return <Accesso client={client} avviso={avviso} suAccesso={() => void dopoAccesso()} />;

  const scheda = (t: Meta["t"]) => (daAprire && daAprire.sede === attiva?.id && daAprire.t === t ? daAprire : undefined);
  const chiave = (t: Meta["t"]) => `${attiva?.id ?? ""}-${vista}-${scheda(t)?.n ?? 0}`;
  const VISTA_DI = { visita: "visite", nuova: "richieste", richiesta: "richieste", richieste: "richieste", paziente: "pazienti", operatore: "operatori", veicolo: "veicoli", conflitti: "conflitti", mappa: "mappa", indirizzi: "indirizzi", messaggi: "messaggi" } as const;
  function mostra(v: Vista, sede?: string, m?: Meta) {
    const id = m && ("id" in m ? m.id : "bozza" in m ? m.bozza : undefined);
    setDaAprire(sede && m && id ? { sede, t: m.t, id, bozza: m.t === "visita" ? m.bozza : undefined, n: ++aperture.current } : undefined);
    setInInvio(false);
    setVista(v);
  }
  const vai = (m: Meta) => mostra(VISTA_DI[m.t], attiva?.id, m);
  const apriVisita = (id: string) => vai({ t: "visita", id });
  /** Dal menu: la pagina dall'inizio; se si stava scegliendo la sede, resta quella di prima. */
  function apri(v: Vista) {
    if (attiva && !avviso) setFase("lavoro"); // con un cambio di sede non riuscito, la scelta dice prima perche
    setPermessiDi(undefined);
    mostra(v);
  }
  /** Da un avviso: prima la sede (la conferma il server), poi ciò di cui parla. */
  async function apriDaAvviso(siteId: string, m?: Meta): Promise<boolean> {
    const sede = sedi.find((s) => s.id === siteId);
    if (!sede || !(await confermaSede(sede))) return false;
    if (!m) return true;
    mostra(VISTA_DI[m.t], siteId, m);
    return true;
  }
  const testoSede = attiva ? `${attiva.name} (${attiva.code})` : sedi.length === 0 ? "nessuna sede nel tuo ambito" : "da scegliere";
  const conflitti = apertiConflitti && apertiConflitti.sede === attiva?.id && negate.conflitti !== attiva.id ? apertiConflitti.n : 0;
  const scelta = vuoleSede(vista) && sedi.length > 0 && (fase === "scelta" || !attiva);
  const chi: Chi = {
    ruolo: profilo.role, conSede: attiva !== null, daConfigurare: onboardingAperto, aperta: vista,
    negata: (p) => negate[p] === TUTTE || (attiva !== null && negate[p] === attiva.id),
  };
  const segnali: Segnali = {
    // una pagina negata non ha numeri da aggiornare
    Agenda: segnaleAgenda(negate.avvisi ? undefined : avvisi, conflitti),
    Messaggi: chi.negata("messaggi") ? "" : segnaleMessaggi(messaggi && messaggi.sede === attiva?.id ? messaggi.n : undefined, urgenzeNonLette ? "non_lette" : urgenze?.items.length),
  };
  const statoUrgenze = !ufficio ? undefined : presenza.errore ? "non aggiornato, il server non risponde" : presenza.io ? testoDisponibile(presenza.io) : undefined;

  /** Le pagine che non dipendono dalla sede; per le altre la sede attiva, o la sua scelta. */
  function pagina(p: DatiProfilo) {
    switch (vista) {
      case "impostazioni": return <Impostazioni chi={chi} apri={apri} />;
      case "mio": return <Profilo client={client} nome={p.display_name} presenza={ufficio ? presenza : null} suEsci={() => void uscita()} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} />;
      case "onboarding": return <OnboardingPagina client={client} profilo={p} vai={vaiDaOnboarding} suCompletato={onboardingCompletato} sessioneScaduta={sessioneScaduta} />;
      case "avvisi": return <AvvisiPagina client={client} tenantId={p.tenant_id} attiva={attiva} fuso={attiva?.timezone ?? sedi[0]?.timezone ?? "Europe/Rome"} inCorso={inCorso} suConteggio={contaAvvisi} suApri={apriDaAvviso} suNegato={() => nega("avvisi", TUTTE)} suSedeDiversa={() => sedeNonValida(409)} sessioneScaduta={sessioneScaduta} />;
      case "account": return <GestioneAccount client={client} profilo={p} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} vaiAlMioAccount={() => setVista("mio")} vaiAiPermessi={(id) => { setPermessiDi(id); setVista("permessi"); }} />;
      case "cataloghi": return <Cataloghi client={client} profilo={p} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} />;
      case "formati": return <FormatiPagina client={client} profilo={p} sessioneScaduta={sessioneScaduta} />;
      case "sedi": return <SediPagina client={client} profilo={p} sessioneScaduta={sessioneScaduta} suSediCambiate={sediCambiate} />;
      case "marchio": return <MarchioPagina client={client} profilo={p} logoUrl={logoUrl} suAggiornato={marchioAggiornato} sessioneScaduta={sessioneScaduta} />;
      case "statistiche": return <StatistichePagina client={client} profilo={p} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} />;
      case "permessi": return <Permessi key={permessiDi ?? "elenco"} client={client} profilo={p} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} accountIniziale={permessiDi} />;
    }
    if (scelta) {
      return (
        <SceltaSede
          key={sedi.map((s) => s.id).join()}
          sedi={sedi}
          attiva={attiva}
          avviso={avviso}
          inCorso={inCorso}
          suConferma={(s) => void confermaSede(s)}
          suAnnulla={attiva ? () => setFase("lavoro") : undefined}
        />
      );
    }
    return contesto ? <ProviderSede value={contesto}>{paginaDiSede(vista, contesto.sede.id)}</ProviderSede> : <>{avviso && <Messaggio testo={avviso} />}<p>Nessuna sede selezionabile con questo accesso.</p></>;
  }
  function paginaDiSede(v: Exclude<Vista, "impostazioni" | "mio" | "onboarding" | "avvisi" | "account" | "cataloghi" | "formati" | "sedi" | "marchio" | "statistiche" | "permessi">, sede: string) {
    const suNegato = () => nega(v, sede);
    switch (v) {
      case "operatori": return <OperatoriPagina key={chiave("operatore")} iniziale={scheda("operatore")?.id} client={client} suNegato={suNegato} />;
      case "veicoli": return <VeicoliPagina key={chiave("veicolo")} iniziale={scheda("veicolo")?.id} client={client} suNegato={suNegato} />;
      case "pazienti": return <PazientiPagina key={chiave("paziente")} iniziale={scheda("paziente")?.id} client={client} suNegato={suNegato} />;
      case "richieste": return <RichiestePagina key={`${chiave("richiesta")}-${scheda("nuova")?.n ?? 0}`} client={client} richiestaIniziale={scheda("richiesta")?.id} bozzaIniziale={scheda("nuova")?.id} suNegato={suNegato} />;
      case "conflitti": return <ConflittiPagina key={sede} client={client} suNegato={suNegato} suAperti={(n) => setApertiConflitti({ sede, n })} suApriRichiesta={(id) => vai({ t: "richiesta", id })} suApriVisita={apriVisita} />;
      case "messaggi": return <MessaggiPagina key={sede} client={client} urgenze={urgenze} urgenzeNonLette={urgenzeNonLette} rileggiUrgenze={rileggiUrgenze} suNegato={suNegato} suConteggio={(n) => setMessaggi({ sede, n })} />;
      case "annunci": return <AnnunciPagina key={sede} client={client} />;
      case "mappa": return <MappaPagina key={sede} client={client} suNegato={suNegato} suApriVisita={apriVisita} />;
      case "indirizzi": return <IndirizziPagina key={sede} client={client} suNegato={suNegato} suApriVisita={apriVisita} />;
      case "checklist": return <ChecklistPagina key={sede} client={client} suNegato={suNegato} />;
      case "turni": return <TurniPagina key={sede} client={client} suNegato={suNegato} />;
      default: return <Lavoro key={chiave("visita")} client={client} pagina={v} visita={scheda("visita")} vai={vai} suInvio={setInInvio} />;
    }
  }
  return (
    <>
      <header className="testata">
        <div className="chi">
          <dl className="contesto">
            <div className="marchio-azienda">
              <dt className="solo-lettore">Azienda:</dt>
              <dd>
                {logoUrl && <img className="logo-azienda" src={logoUrl} alt={`Logo di ${marchio?.display_name ?? profilo.tenant_name}`} />}
                <span className="nome-azienda">{marchio?.display_name ?? profilo.tenant_name}</span>
              </dd>
            </div>
            <div><dt>Sede:</dt> <dd>{inCorso ? "cambio in corso…" : testoSede}</dd></div>
          </dl>
          {!scelta && (sedi.length > 1 || (sedi.length === 1 && !attiva)) && (
            <button type="button" className="collegamento" disabled={inInvio || inCorso} onClick={() => { if (attiva) setAvviso(undefined); mostra("inizio"); setFase("scelta"); }}>{attiva ? "Cambia sede" : "Scegli la sede"}</button>
          )}
        </div>
        <Sezioni chi={chi} segnali={segnali} fermo={inInvio} apri={apri} />
      </header>
      <main className="contenuto" data-pagina={vista}>
        <PagineSezione chi={chi} segnali={{ avvisi: segnaleAvvisi(avvisi), conflitti: conflitti > 0 ? `${conflitti} da sistemare` : "" }} fermo={inInvio} apri={apri} />
        {statoUrgenze && statoUrgenze !== "disponibile" && vista !== "mio" && <p role="status" className="stato-urgenze">Per le urgenze sei: <strong>{statoUrgenze}</strong></p>}
        {ufficio && presenza.nonSalvato && <Messaggio testo="Errore: il cambio della tua disponibilità per le urgenze non è confermato. Guarda in Il mio profilo come risulti e riprova." />}
        {ufficio && vista !== "messaggi" && urgenze && (urgenze.waiting_count > 0 || passate > 0) && (
          <div className="messaggio attenzione striscia-urgenze" role="alert">
            <span>Attenzione: {[urgenze.waiting_count > 0 ? inAttesa(urgenze.waiting_count) : "", passate > 0 ? `${passate} ${passate === 1 ? "urgenza passata" : "urgenze passate"} a te` : ""].filter(Boolean).join(", ")}.</span>
            <button type="button" onClick={() => apri("messaggi")}>Apri i messaggi urgenti</button>
          </div>
        )}
        {/* key: mentre la pagina nuova si scarica, di quella di prima non resta niente, nemmeno nascosto */}
        <Suspense key={scelta ? "scelta" : vuoleSede(vista) ? `${vista}-${attiva?.id ?? ""}` : vista} fallback={<p>Caricamento pagina…</p>}>{pagina(profilo)}</Suspense>
      </main>
    </>
  );
}
