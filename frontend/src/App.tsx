// Hub web: accesso, shell con azienda e sede sempre visibili, scelta e cambio sede (W-HUB-016, HCM-09 UI-PR-01).
// Il server e autoritativo: la sede diventa attiva solo dopo la risposta di POST /me/context; l'ultima sede non
// si ricorda tra sessioni (nessun localStorage); le bozze stanno solo in memoria; 401 pulisce tutto.
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { elencoSedi, esci, impostaSede, leggiProfilo, type Profilo, type Sede } from "./api/accesso";
import { creaArchivioBozze } from "./api/bozze";
import { creaClient, creaClientConSessione, type Client } from "./api/client";
import Accesso from "./componenti/Accesso";
import Lavoro from "./componenti/Lavoro";
import Account from "./pagine/Account";
import SceltaSede from "./componenti/SceltaSede";
import { ProviderSede, type ContestoSede } from "./contesto/sede";
import { leggiMarchio, type Marchio } from "./marchio/api";
import { useLogoUrl } from "./marchio/useLogo";
import { leggiOnboarding } from "./onboarding/api";
import { leggiCentro, RILETTURA_AVVISI_MS, type Centro } from "./avvisi/api";
import { leggiConversazioni, RILETTURA_CHAT_MS, RILETTURA_MENU_MS } from "./messaggi/api";
import { Messaggio } from "./componenti/moduli";
import { testoMenu } from "./messaggi/testi";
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
function testoMenuAvvisi(a: ContoAvvisi): string {
  if (a === "non_letti") return "Avvisi (non aggiornati)";
  const parti = [a?.daLeggere ? `${a.daLeggere} da leggere` : "", a?.urgenti ? `${a.urgenti} ${a.urgenti === 1 ? "urgente" : "urgenti"}` : ""].filter(Boolean);
  return parti.length ? `Avvisi (${parti.join(", ")})` : "Avvisi";
}
type Vista = "lavoro" | "avvisi" | "messaggi" | "annunci" | "mio" | "account" | "permessi" | "cataloghi" | "operatori" | "veicoli" | "pazienti" | "richieste" | "conflitti" | "mappa" | "indirizzi" | "checklist" | "turni" | "sedi" | "marchio" | "formati" | "onboarding" | "statistiche";

type Fase = "verifica" | "accesso" | "lavoro" | "scelta";

const MSG_409 = "La sede attiva non corrisponde più a quella di questa sessione. Scegli di nuovo la sede.";
const MSG_404 = "La sede non è più disponibile per il tuo accesso. Scegli un'altra sede.";

export default function App({ client: dato }: { client?: Client }) {
  const client = useMemo(
    () => dato ?? (typeof window === "undefined" ? creaClient("") : creaClientConSessione(window.location.origin).client),
    [dato],
  );
  const bozze = useRef(creaArchivioBozze()).current;
  const profiloRef = useRef<Profilo | null>(null);
  const [fase, setFase] = useState<Fase>("verifica");
  const [profilo, setProfilo] = useState<Profilo | null>(null);
  const [sedi, setSedi] = useState<Sede[]>([]);
  const [attiva, setAttiva] = useState<Sede | null>(null);
  const [avviso, setAvviso] = useState<string | undefined>();
  const [inCorso, setInCorso] = useState(false);
  const [vista, setVista] = useState<Vista>("lavoro");
  const [permessiDi, setPermessiDi] = useState<string | undefined>();
  // Marchio dell'azienda (W-CFG-005): nome e logo nell'intestazione. Solo dal server; se manca, resta il nome di registro.
  const [marchio, setMarchio] = useState<Marchio | null>(null);
  // Configurazione iniziale (W-CFG-010): voce visibile solo se il server risponde e non e completata; al primo accesso
  // si apre da sola. Scompare al completamento (lo dice il server).
  const [onboardingAperto, setOnboardingAperto] = useState(false);
  // Sede per cui il server ha negato `operativo.operatori.gestire` (403 sull'elenco): la voce di menu si nasconde.
  const [senzaOperatori, setSenzaOperatori] = useState<string | undefined>();
  // Sede per cui il server ha negato `operativo.risorse.gestire` (403 sull'elenco dei veicoli): la voce si nasconde.
  const [senzaVeicoli, setSenzaVeicoli] = useState<string | undefined>();
  // Sede per cui il server ha negato la lettura dei pazienti (403): la voce si nasconde.
  const [senzaPazienti, setSenzaPazienti] = useState<string | undefined>();
  // Sede per cui il server ha negato `operativo.richieste.creare` (403 sull'elenco delle richieste): la voce si nasconde.
  const [senzaRichieste, setSenzaRichieste] = useState<string | undefined>();
  // Conflitti operativi (W-VIS-001): voce nascosta dopo un 403; accanto, il numero di conflitti aperti detto dal server.
  const [senzaConflitti, setSenzaConflitti] = useState<string | undefined>();
  const [apertiConflitti, setApertiConflitti] = useState<{ sede: string; n: number } | undefined>();
  /** Scheda da aprire arrivando da un'altra pagina (mai nell'indirizzo del browser). */
  const [daAprire, setDaAprire] = useState<{ sede: string; t: Meta["t"]; id: string } | undefined>();
  // Avvisi di tutte le sedi (W-LIF-006): numero nel menu, riletto da ogni pagina; voce nascosta dopo un 403.
  const [avvisi, setAvvisi] = useState<ContoAvvisi>();
  const [senzaAvvisi, setSenzaAvvisi] = useState(false);
  // Messaggi degli operatori nella sede attiva (W-CHT-002): quanti da leggere; voce nascosta dopo un 403.
  const [messaggi, setMessaggi] = useState<{ sede: string; n: number | "non_letti" } | undefined>();
  const [senzaMessaggi, setSenzaMessaggi] = useState<string | undefined>();
  // Sedi per cui il server ha negato la mappa dei mezzi o le proposte di indirizzo (403): le voci si nascondono.
  const [senzaMappa, setSenzaMappa] = useState<string | undefined>();
  const [senzaIndirizzi, setSenzaIndirizzi] = useState<string | undefined>();
  const [senzaChecklist, setSenzaChecklist] = useState<string | undefined>();
  // Sede per cui il server ha negato `operativo.turni.importare` (403 sui turni): la voce si nasconde.
  const [senzaTurni, setSenzaTurni] = useState<string | undefined>();
  const [paginaLavoro, setPaginaLavoro] = useState<"parametri" | undefined>();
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
      setVista("lavoro");
      setPermessiDi(undefined);
      setMarchio(null);
      setOnboardingAperto(false);
      setPaginaLavoro(undefined);
      setSenzaOperatori(undefined);
      setSenzaVeicoli(undefined);
      setSenzaPazienti(undefined);
      setSenzaRichieste(undefined);
      setSenzaConflitti(undefined);
      setApertiConflitti(undefined);
      setAvvisi(undefined);
      setSenzaAvvisi(false);
      setMessaggi(undefined);
      setSenzaMessaggi(undefined);
      setDaAprire(undefined);
      setSenzaTurni(undefined);
      setSenzaMappa(undefined);
      setSenzaIndirizzi(undefined);
      setAvviso(messaggio);
      setFase("accesso");
    },
    [bozze],
  );
  const sessioneScaduta = useCallback(() => allAccesso("Sessione scaduta. Accedi di nuovo."), [allAccesso]);

  const iniziaDaProfilo = useCallback(
    async (p: Profilo) => {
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
      setVista((v) => (v === "lavoro" ? "onboarding" : v));
    });
    return () => c.abort();
  }, [client, tenantId, ruolo]);
  // Numero dei conflitti aperti: riletto al cambio di sede e di pagina; un errore non disturba (la voce resta senza numero).
  const sedeAttiva = attiva?.id;
  useEffect(() => {
    if (!tenantId || !sedeAttiva || fase !== "lavoro" || vista === "conflitti" || senzaConflitti === sedeAttiva || (ruolo !== "direzione" && ruolo !== "amministrativo")) return;
    const c = new AbortController();
    void elencoConflitti(client, tenantId, sedeAttiva, { stato: "aperto" }, { limite: 1, segnale: c.signal }).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") {
        setApertiConflitti({ sede: sedeAttiva, n: e.dati.aperti });
      } else {
        setApertiConflitti(undefined);
        if (e.tipo === "problema" && e.problema.stato === 403) setSenzaConflitti(sedeAttiva);
      }
    }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, sedeAttiva, ruolo, vista, fase, senzaConflitti]);
  const contaAvvisi = useCallback((c: Centro) => setAvvisi({ daLeggere: c.unread_count, urgenti: c.urgent_count }), []);
  useEffect(() => {
    if (!tenantId || senzaAvvisi || vista === "avvisi" || (ruolo !== "direzione" && ruolo !== "amministrativo")) return; // la pagina conta da sé
    const c = new AbortController();
    const leggi = () => void leggiCentro(client, tenantId, { stato: "aperto", gravita: "urgente", daLeggere: true }, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") return contaAvvisi(e.dati);
      if (e.tipo === "scaduta") return sessioneScaduta();
      setAvvisi("non_letti"); // un numero vecchio, o nessun numero, direbbe che va tutto bene
      if (e.tipo === "problema" && e.problema.stato === 403) setSenzaAvvisi(true);
    }, () => undefined);
    leggi();
    const t = setInterval(leggi, RILETTURA_AVVISI_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [client, tenantId, ruolo, vista, senzaAvvisi, contaAvvisi, sessioneScaduta]);
  useEffect(() => {
    if (!tenantId || !sedeAttiva || fase !== "lavoro" || vista === "messaggi" || senzaMessaggi === sedeAttiva || (ruolo !== "direzione" && ruolo !== "amministrativo")) return; // la pagina conta da sé
    const c = new AbortController();
    const leggi = () => void leggiConversazioni({ client, tenantId, siteId: sedeAttiva }, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") return setMessaggi({ sede: sedeAttiva, n: e.dati.unread_count });
      if (e.tipo === "scaduta") return sessioneScaduta();
      setMessaggi({ sede: sedeAttiva, n: "non_letti" });
      if (e.tipo === "problema" && e.problema.stato === 403) setSenzaMessaggi(sedeAttiva);
    }, () => undefined);
    leggi();
    const t = setInterval(leggi, RILETTURA_MENU_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [client, tenantId, sedeAttiva, ruolo, vista, fase, senzaMessaggi, sessioneScaduta]);
  // Urgenze e disponibilità (W-CHT-004, W-CHT-006): da ogni pagina, finché c'è una sede di lavoro.
  const ufficio = useMemo(() => (tenantId && sedeAttiva && fase === "lavoro" && (ruolo === "direzione" || ruolo === "amministrativo") ? { client, tenantId, siteId: sedeAttiva } : null), [client, tenantId, sedeAttiva, fase, ruolo]);
  const { urgenze, nonLette: urgenzeNonLette, rileggi: rileggiUrgenze } = useUrgenze(ufficio, vista === "messaggi" ? RILETTURA_CHAT_MS : RILETTURA_MENU_MS, sessioneScaduta);
  const presenza = usePresenza(ufficio, sessioneScaduta, rileggiUrgenze);
  const passate = urgenze?.items.filter((u) => u.passed_to_me).length ?? 0;
  const vaiDaOnboarding = useCallback((d: Destinazione) => {
    if (d === "parametri") {
      setPaginaLavoro("parametri");
      setVista("lavoro");
    } else setVista(d);
  }, []);
  const onboardingCompletato = useCallback(() => {
    setOnboardingAperto(false);
    setVista("lavoro");
  }, []);

  /** 409/404 su una rotta di sede: nessuna sede attiva, si torna alla scelta e si riallinea l'elenco. */
  const sedeNonValida = useCallback(
    (codice: 404 | 409) => {
      setAttiva(null);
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

  // Solo per mostrare o nascondere le voci di menu: i permessi veri li decide il server a ogni richiesta (403).
  const gestore = profilo.role === "direzione" || profilo.role === "amministrativo";
  const direzione = profilo.role === "direzione";
  const scheda = (t: Meta["t"]) => (daAprire && daAprire.sede === attiva?.id && daAprire.t === t ? daAprire.id : undefined);
  const chiave = (t: Meta["t"]) => `${attiva?.id ?? ""}-${scheda(t) ?? ""}`;
  const VISTA_DI = { nuova: "richieste", richiesta: "richieste", richieste: "richieste", paziente: "pazienti", operatore: "operatori", veicolo: "veicoli", conflitti: "conflitti", mappa: "mappa", indirizzi: "indirizzi", messaggi: "messaggi" } as const;
  function vaiDaLavoro(m: Exclude<Meta, { t: "visita" }>) {
    const id = "id" in m ? m.id : "bozza" in m ? m.bozza : undefined;
    setDaAprire(attiva && id ? { sede: attiva.id, t: m.t, id } : undefined);
    setVista(VISTA_DI[m.t]);
  }
  function apriVisita(id: string) {
    setPaginaLavoro(undefined);
    setDaAprire(attiva ? { sede: attiva.id, t: "visita", id } : undefined);
    setVista("lavoro");
  }
  /** Da un avviso: prima la sede (la conferma il server), poi ciò di cui parla. */
  async function apriDaAvviso(siteId: string, m?: Meta): Promise<boolean> {
    const sede = sedi.find((s) => s.id === siteId);
    if (!sede || !(await confermaSede(sede))) return false;
    if (!m) return true;
    setPaginaLavoro(undefined);
    setDaAprire("id" in m ? { sede: siteId, t: m.t, id: m.id } : undefined);
    setVista(m.t === "visita" ? "lavoro" : VISTA_DI[m.t]);
    return true;
  }
  const testoSede = attiva ? `${attiva.name} (${attiva.code})` : sedi.length === 0 ? "nessuna sede nel tuo ambito" : "da scegliere";
  return (
    <>
      <header className="intestazione">
        <span className="marchio">HCM Hub</span>
        <dl className="contesto">
          <div className="marchio-azienda">
            <dt>Azienda:</dt>
            <dd>
              {logoUrl && <img className="logo-azienda" src={logoUrl} alt={`Logo di ${marchio?.display_name ?? profilo.tenant_name}`} />}
              <span className="nome-azienda">{marchio?.display_name ?? profilo.tenant_name}</span>
            </dd>
          </div>
          <div><dt>Sede:</dt> <dd>{inCorso ? "cambio in corso…" : testoSede}</dd></div>
          {ufficio && (presenza.io || presenza.errore) && <div role="status"><dt>Per le urgenze sei:</dt> <dd>{presenza.errore || !presenza.io ? "non aggiornato, il server non risponde" : testoDisponibile(presenza.io)}</dd></div>}
        </dl>
        {ufficio && presenza.io && (
          <button type="button" disabled={presenza.inCorso} onClick={() => void presenza.cambia(!presenza.io!.unavailable)}>{presenza.io.unavailable ? "Torna disponibile" : "Non sono disponibile"}</button>
        )}
        {onboardingAperto && (
          <button type="button" aria-current={vista === "onboarding" ? "page" : undefined} onClick={() => setVista("onboarding")}>Configurazione iniziale</button>
        )}
        {gestore && (!senzaAvvisi || vista === "avvisi") && (
          <button type="button" aria-current={vista === "avvisi" ? "page" : undefined} onClick={() => setVista("avvisi")}>{testoMenuAvvisi(avvisi)}</button>
        )}
        {gestore && attiva && (senzaMessaggi !== attiva.id || vista === "messaggi") && (
          <button type="button" aria-current={vista === "messaggi" ? "page" : undefined} onClick={() => setVista("messaggi")}>{testoMenu(messaggi?.sede === attiva.id ? messaggi.n : undefined, urgenzeNonLette ? "non_lette" : urgenze?.items.length)}</button>
        )}
        {gestore && attiva && (
          <button type="button" aria-current={vista === "annunci" ? "page" : undefined} onClick={() => setVista("annunci")}>Annunci</button>
        )}
        {gestore && (
          <button type="button" aria-current={vista === "account" ? "page" : undefined} onClick={() => setVista("account")}>Account</button>
        )}
        {gestore && (
          <button type="button" aria-current={vista === "cataloghi" ? "page" : undefined} onClick={() => setVista("cataloghi")}>Cataloghi</button>
        )}
        {gestore && attiva && (senzaOperatori !== attiva.id || vista === "operatori") && (
          <button type="button" aria-current={vista === "operatori" ? "page" : undefined} onClick={() => { setDaAprire(undefined); setVista("operatori"); }}>Operatori</button>
        )}
        {gestore && attiva && (senzaVeicoli !== attiva.id || vista === "veicoli") && (
          <button type="button" aria-current={vista === "veicoli" ? "page" : undefined} onClick={() => { setDaAprire(undefined); setVista("veicoli"); }}>Veicoli</button>
        )}
        {gestore && attiva && (senzaPazienti !== attiva.id || vista === "pazienti") && (
          <button type="button" aria-current={vista === "pazienti" ? "page" : undefined} onClick={() => { setDaAprire(undefined); setVista("pazienti"); }}>Pazienti</button>
        )}
        {gestore && attiva && (senzaRichieste !== attiva.id || vista === "richieste") && (
          <button type="button" aria-current={vista === "richieste" ? "page" : undefined} onClick={() => { setDaAprire(undefined); setVista("richieste"); }}>Richieste</button>
        )}
        {gestore && attiva && (senzaConflitti !== attiva.id || vista === "conflitti") && (
          <button type="button" aria-current={vista === "conflitti" ? "page" : undefined} onClick={() => setVista("conflitti")}>Conflitti operativi{apertiConflitti?.sede === attiva.id && apertiConflitti.n > 0 ? ` (${apertiConflitti.n} ${apertiConflitti.n === 1 ? "aperto" : "aperti"})` : ""}</button>
        )}
        {gestore && attiva && (senzaMappa !== attiva.id || vista === "mappa") && (
          <button type="button" aria-current={vista === "mappa" ? "page" : undefined} onClick={() => setVista("mappa")}>Mappa dei mezzi</button>
        )}
        {gestore && attiva && (senzaIndirizzi !== attiva.id || vista === "indirizzi") && (
          <button type="button" aria-current={vista === "indirizzi" ? "page" : undefined} onClick={() => setVista("indirizzi")}>Indirizzi da controllare</button>
        )}
        {gestore && attiva && (senzaChecklist !== attiva.id || vista === "checklist") && (
          <button type="button" aria-current={vista === "checklist" ? "page" : undefined} onClick={() => setVista("checklist")}>Checklist</button>
        )}
        {gestore && attiva && (senzaTurni !== attiva.id || vista === "turni") && (
          <button type="button" aria-current={vista === "turni" ? "page" : undefined} onClick={() => setVista("turni")}>Turni</button>
        )}
        {gestore && (
          <button type="button" aria-current={vista === "sedi" ? "page" : undefined} onClick={() => setVista("sedi")}>Sedi</button>
        )}
        {gestore && (
          <button type="button" aria-current={vista === "marchio" ? "page" : undefined} onClick={() => setVista("marchio")}>Logo e nome</button>
        )}
        {gestore && (
          <button type="button" aria-current={vista === "formati" ? "page" : undefined} onClick={() => setVista("formati")}>Formati Excel</button>
        )}
        {direzione && (
          <button type="button" aria-current={vista === "statistiche" ? "page" : undefined} onClick={() => setVista("statistiche")}>Statistiche</button>
        )}
        {direzione && (
          <button type="button" aria-current={vista === "permessi" ? "page" : undefined} onClick={() => { setPermessiDi(undefined); setVista("permessi"); }}>Permessi e deleghe</button>
        )}
        <button type="button" aria-current={vista === "mio" ? "page" : undefined} onClick={() => setVista("mio")}>Il mio account</button>
        {vista !== "lavoro" && <button type="button" onClick={() => { setPaginaLavoro(undefined); setDaAprire(undefined); setVista("lavoro"); }}>Torna al lavoro</button>}
        {sedi.length > 1 && fase === "lavoro" && vista === "lavoro" && (
          <button type="button" onClick={() => { setAvviso(undefined); setFase("scelta"); }}>Cambia sede</button>
        )}
        <button type="button" onClick={() => void uscita()}>Esci</button>
      </header>
      <main className="contenuto">
        {ufficio && presenza.nonSalvato && <Messaggio testo="Errore: il cambio della tua disponibilità per le urgenze non è confermato. Guarda in alto come risulti e riprova." />}
        {ufficio && vista !== "messaggi" && urgenze && (urgenze.waiting_count > 0 || passate > 0) && (
          <div className="messaggio attenzione striscia-urgenze" role="alert">
            <span>Attenzione: {[urgenze.waiting_count > 0 ? inAttesa(urgenze.waiting_count) : "", passate > 0 ? `${passate} ${passate === 1 ? "urgenza passata" : "urgenze passate"} a te` : ""].filter(Boolean).join(", ")}.</span>
            <button type="button" onClick={() => setVista("messaggi")}>Apri i messaggi urgenti</button>
          </div>
        )}
        {vista === "onboarding" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <OnboardingPagina client={client} profilo={profilo} vai={vaiDaOnboarding} suCompletato={onboardingCompletato} sessioneScaduta={sessioneScaduta} />
          </Suspense>
        ) : vista === "avvisi" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <AvvisiPagina client={client} tenantId={profilo.tenant_id} attiva={attiva} fuso={attiva?.timezone ?? sedi[0]?.timezone ?? "Europe/Rome"} inCorso={inCorso} suConteggio={contaAvvisi} suApri={apriDaAvviso} suNegato={() => setSenzaAvvisi(true)} suSedeDiversa={() => sedeNonValida(409)} sessioneScaduta={sessioneScaduta} />
          </Suspense>
        ) : vista === "mio" ? (
          <Account client={client} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} />
        ) : vista === "account" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <GestioneAccount
              client={client}
              profilo={profilo}
              sessioneScaduta={sessioneScaduta}
              fuso={attiva?.timezone}
              vaiAlMioAccount={() => setVista("mio")}
              vaiAiPermessi={(id) => { setPermessiDi(id); setVista("permessi"); }}
            />
          </Suspense>
        ) : vista === "cataloghi" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <Cataloghi client={client} profilo={profilo} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} />
          </Suspense>
        ) : vista === "operatori" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <OperatoriPagina key={chiave("operatore")} iniziale={scheda("operatore")} client={client} suNegato={() => setSenzaOperatori(contesto.sede.id)} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per gestire gli operatori scegli prima la sede di lavoro.</p>
          )
        ) : vista === "veicoli" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <VeicoliPagina key={chiave("veicolo")} iniziale={scheda("veicolo")} client={client} suNegato={() => setSenzaVeicoli(contesto.sede.id)} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per gestire i veicoli scegli prima la sede di lavoro.</p>
          )
        ) : vista === "pazienti" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <PazientiPagina key={chiave("paziente")} iniziale={scheda("paziente")} client={client} suNegato={() => setSenzaPazienti(contesto.sede.id)} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per gestire i pazienti scegli prima la sede di lavoro.</p>
          )
        ) : vista === "richieste" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <RichiestePagina key={`${chiave("richiesta")}-${scheda("nuova") ?? ""}`} client={client} richiestaIniziale={scheda("richiesta")} bozzaIniziale={scheda("nuova")} suNegato={() => setSenzaRichieste(contesto.sede.id)} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per gestire le richieste scegli prima la sede di lavoro.</p>
          )
        ) : vista === "conflitti" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <ConflittiPagina
                  key={contesto.sede.id}
                  client={client}
                  suNegato={() => setSenzaConflitti(contesto.sede.id)}
                  suAperti={(n) => setApertiConflitti({ sede: contesto.sede.id, n })}
                  suApriRichiesta={(id) => { setDaAprire({ sede: contesto.sede.id, t: "richiesta", id }); setVista("richieste"); }}
                  suApriVisita={apriVisita}
                />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per vedere i conflitti scegli prima la sede di lavoro.</p>
          )
        ) : vista === "messaggi" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <MessaggiPagina key={contesto.sede.id} client={client} urgenze={urgenze} urgenzeNonLette={urgenzeNonLette} rileggiUrgenze={rileggiUrgenze} suNegato={() => setSenzaMessaggi(contesto.sede.id)} suConteggio={(n) => setMessaggi({ sede: contesto.sede.id, n })} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per leggere i messaggi scegli prima la sede di lavoro.</p>
          )
        ) : vista === "annunci" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <AnnunciPagina key={contesto.sede.id} client={client} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per leggere gli annunci scegli prima la sede di lavoro.</p>
          )
        ) : vista === "mappa" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <MappaPagina key={contesto.sede.id} client={client} suNegato={() => setSenzaMappa(contesto.sede.id)} suApriVisita={apriVisita} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per vedere la mappa dei mezzi scegli prima la sede di lavoro.</p>
          )
        ) : vista === "indirizzi" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <IndirizziPagina key={contesto.sede.id} client={client} suNegato={() => setSenzaIndirizzi(contesto.sede.id)} suApriVisita={apriVisita} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per controllare gli indirizzi scegli prima la sede di lavoro.</p>
          )
        ) : vista === "checklist" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <ChecklistPagina key={contesto.sede.id} client={client} suNegato={() => setSenzaChecklist(contesto.sede.id)} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per gestire le checklist scegli prima la sede di lavoro.</p>
          )
        ) : vista === "turni" ? (
          contesto ? (
            <ProviderSede value={contesto}>
              <Suspense fallback={<p>Caricamento pagina…</p>}>
                <TurniPagina key={contesto.sede.id} client={client} suNegato={() => setSenzaTurni(contesto.sede.id)} />
              </Suspense>
            </ProviderSede>
          ) : (
            <p>Per gestire i turni scegli prima la sede di lavoro.</p>
          )
        ) : vista === "formati" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <FormatiPagina client={client} profilo={profilo} sessioneScaduta={sessioneScaduta} />
          </Suspense>
        ) : vista === "sedi" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <SediPagina client={client} profilo={profilo} sessioneScaduta={sessioneScaduta} suSediCambiate={sediCambiate} />
          </Suspense>
        ) : vista === "marchio" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <MarchioPagina client={client} profilo={profilo} logoUrl={logoUrl} suAggiornato={marchioAggiornato} sessioneScaduta={sessioneScaduta} />
          </Suspense>
        ) : vista === "statistiche" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <StatistichePagina client={client} profilo={profilo} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} />
          </Suspense>
        ) : vista === "permessi" ? (
          <Suspense fallback={<p>Caricamento pagina…</p>}>
            <Permessi key={permessiDi ?? "elenco"} client={client} profilo={profilo} sessioneScaduta={sessioneScaduta} fuso={attiva?.timezone} accountIniziale={permessiDi} />
          </Suspense>
        ) : fase === "scelta" ? (
          <SceltaSede
            key={sedi.map((s) => s.id).join()}
            sedi={sedi}
            attiva={attiva}
            avviso={avviso}
            inCorso={inCorso}
            suConferma={(s) => void confermaSede(s)}
            suAnnulla={attiva ? () => setFase("lavoro") : undefined}
          />
        ) : contesto ? (
          <ProviderSede value={contesto}>
            <Lavoro key={contesto.sede.id} client={client} paginaIniziale={paginaLavoro} visitaIniziale={scheda("visita")} vai={vaiDaLavoro} />
          </ProviderSede>
        ) : (
          <p>Nessuna sede selezionabile con questo accesso.</p>
        )}
      </main>
    </>
  );
}
