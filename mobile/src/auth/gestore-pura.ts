/**
 * Gestore dell'accesso persistente (W-APP-011, REQ-APP-011, CA-APP-011-01). Logica pura: rete, archivio
 * sicuro, biometria e coda sono iniettati.
 *
 * - Avvio con refresh salvato: si rinnova senza password. Esito 401 -> Accesso ("Sessione terminata",
 *   refresh e ticket svuotati); rete assente o errore del server -> la sessione resta "non verificata".
 * - Accesso: codice azienda + username + password (DEC-35), poi TOTP se richiesto. Nessun ticket prima del
 *   completamento. Un solo messaggio per qualunque credenziale sbagliata.
 * - Mai cancellare la coda locale: DEC-30. Si perde l'accesso, non i dati.
 * - Il logout è rifiutato se l'account ha operazioni non ancora inviate.
 * - Biometria: fail closed. Un errore nel leggere la preferenza porta all'Accesso, mai allo sblocco saltato.
 * - Corse: un contatore di generazione cresce a ogni cambio di sessione (401, logout, chiusura locale, login);
 *   dopo ogni attesa asincrona non si scrive lo stato se la generazione o la fase attesa sono cambiate.
 */
import type { VistaPorta } from "./porta-offline-pura";
import { type Biometria, type Istante, serveSblocco } from "./biometria-pura";
import { SessioneMobile, type ArchivioRefresh } from "./sessione-pura";
import {
  MSG_BLOCCO_SCHERMO_ANCORA_ASSENTE,
  MSG_WIPE_ERRORE_LOCALE,
  MSG_WIPE_ERRORE_RETE,
  MSG_WIPE_ERRORE_RIFIUTO,
  classificaFrame,
  esitoDaConteggio,
  inviaConferma,
  rottaDelWipe,
  valutaBloccoSchermo,
  type ArchivioFlagWipe,
  type FlagWipe,
  type FrameWs,
  type VistaWipe,
} from "./wipe-pura";
import {
  applicaHandshake,
  grantDaPresentare,
  scartaGrant,
  leggiRisposta,
  leggiSalvato,
  oraStimata,
  revoca,
  valutaTitolo,
  type TitoloLocale,
  type VistaTitolo,
} from "./titolo-offline-pura";

/** Titolo offline per account (chiave = tenant + account): mai visibile a un altro account. */
export interface ArchivioTitolo {
  leggi(identita: Identita): Promise<string | null>;
  salva(identita: Identita, valore: string): Promise<void>;
  cancella(identita: Identita): Promise<void>;
}

/** Identificativo dell'installazione: generato una volta, non legato all'account, sopravvive a logout e 401. */
export interface ArchivioInstallazione {
  leggi(): Promise<string | null>;
  salva(valore: string): Promise<void>;
}

/**
 * Marcatura delle voci locali in sospeso (W-OFF-002), per tenant+account, nell'archivio sicuro. Si scrive PRIMA di
 * salvare il titolo revocato e si cancella solo a marcatura riuscita: un riavvio la ritrova e non abilita l'invio.
 */
export interface ArchivioRevocaPendente {
  leggi(identita: Identita): Promise<boolean>;
  imposta(identita: Identita): Promise<void>;
  cancella(identita: Identita): Promise<void>;
}

export interface OpzioniTitolo {
  readonly archivio: ArchivioTitolo;
  readonly revocaPendente?: ArchivioRevocaPendente;
  readonly installazione: ArchivioInstallazione;
  readonly nuovoUuid: () => string;
}

/**
 * Cancellazione remota (W-SEC-007, DEC-44). Le voci della coda non inviate restano cifrate e passano a
 * "da_verificare"; si cancellano marcatore dell'operazione aperta, titolo, marcatura di revoca e preferenze.
 */
export interface OpzioniWipe {
  readonly flag: ArchivioFlagWipe;
  /** Marca "da_verificare" le voci non inviate di ogni account (le tiene cifrate). Idempotente. */
  readonly marcaPendenti: () => Promise<void>;
  /** Voci rimaste sul telefono dopo la pulizia: è il numero dichiarato al server. */
  readonly contaTenute: () => Promise<number>;
  /** Cancella il marcatore dell'operazione aperta, il titolo e la marcatura di revoca (nessuna voce della coda). */
  readonly cancellaDati: (identita: Identita | null) => Promise<void>;
  readonly attendi?: (ms: number) => Promise<void>;
  readonly pause?: readonly number[];
}

export interface ArchivioIdentita {
  leggi(): Promise<string | null>;
  salva(valore: string): Promise<void>;
  cancella(): Promise<void>;
}

export interface Identita {
  readonly tenantId: string;
  readonly accountId: string;
}

export type PassoAccesso = "credenziali" | "totp" | "cambio_password";

export type StatoSessione =
  | { readonly fase: "avvio" }
  | { readonly fase: "sblocco" }
  /** Il telefono non ha un blocco schermo (DEC-45): nessun dato aperto finché non lo imposta. */
  | { readonly fase: "blocco_schermo"; readonly identita: Identita; readonly errore: string | null }
  /** Cancellazione remota in corso o conclusa (DEC-43/44): nessun dato di lavoro. */
  | { readonly fase: "wipe"; readonly vista: VistaWipe }
  | {
      readonly fase: "accesso";
      readonly passo: PassoAccesso;
      /** Avviso informativo (es. "Sessione terminata"). */
      readonly avviso: string | null;
      readonly errore: string | null;
      readonly inCorso: boolean;
    }
  | {
      readonly fase: "attiva";
      readonly identita: Identita;
      /** `false`: refresh presente ma non ancora confermato dal server (rete assente). */
      readonly verificata: boolean;
      readonly biometriaAttiva: boolean;
    };

export const MSG_SESSIONE_TERMINATA = "Sessione terminata. Accedi di nuovo.";
export const MSG_ACCESSO_NON_RIUSCITO = "Accesso non riuscito. Controlla codice azienda, nome utente e password.";
export const MSG_TOTP_NON_VALIDO = "Codice non valido o scaduto. Riprova o ricomincia l'accesso.";
export const MSG_RETE = "Rete assente: per accedere serve la connessione. Riprova più tardi.";
export const MSG_TROPPI_TENTATIVI = "Troppi tentativi. Attendi qualche minuto e riprova.";
export const MSG_CAMBIO_PASSWORD =
  "Questo account deve cambiare la password al primo accesso. Il cambio non è ancora disponibile nell'app: usa il sito web, poi accedi qui.";
export const MSG_SBLOCCO_FALLITO = "Sblocco non riuscito. Accedi di nuovo con codice azienda, nome utente e password.";

export interface OpzioniGestore {
  readonly baseUrl: string;
  readonly archivio: ArchivioRefresh;
  readonly identita: ArchivioIdentita;
  readonly biometria: Biometria;
  /** Operazioni in attesa di invio dell'account; lancia se non può contarle (il logout allora resta bloccato). */
  readonly contaPendenti: (identita: Identita) => Promise<number>;
  /**
   * Revoca (W-OFF-002, DEC-30, regola provvisoria "opzione A"): marca "da_verificare" le voci non inviate
   * dell'account SOLO quando un handshake con esito 200 riporta `device_revoked=true` (unico segnale certo di
   * revoca amministrativa). Con 401, 403 o titolo presentato `revocato`/`assente` NON si marca: il titolo locale si
   * revoca, l'invio resta chiuso finché un nuovo handshake riuscito non dà titoli nuovi e le voci restano
   * `in_attesa`. La classificazione "da verificare" delle revoche vere la farà il server alla ricezione (M06,
   * canale V6). Chiamata PRIMA di salvare il titolo revocato; se lancia, la marcatura resta in sospeso (anche su
   * disco) e l'invio non si riabilita finché non riesce.
   */
  readonly suRevoca?: (identita: Identita) => Promise<void>;
  /**
   * Il server è stato ripristinato (DEC-222): rimette in coda ciò che può aver dimenticato. Chiamata a ogni handshake che lo dice,
   * PRIMA di riaprire l'invio, perché quelle voci vengono prima delle altre. Se lancia, l'invio resta chiuso e si ritenta.
   */
  readonly suRipristino?: (identita: Identita, r: { readonly da: number; readonly a: number }) => Promise<unknown>;
  /** Titolo offline (W-OFF-003). Assente: l'handshake non parte (es. test dell'accesso). */
  readonly titolo?: OpzioniTitolo;
  /** Cancellazione remota. Richiede `titolo` (serve l'identificativo dell'installazione). */
  readonly wipe?: OpzioniWipe;
  /**
   * Livello di blocco schermo del telefono (`getEnrolledLevelAsync` di expo-local-authentication: 0 = nessuno).
   * Assente: nessun controllo (test). Se lancia, vale "assente" (fail closed).
   */
  readonly bloccoSchermo?: () => Promise<number>;
  readonly fetchImpl?: typeof fetch;
  readonly ora?: () => number;
  /** Tempo monotono in ms (default `performance.now`, se assente `ora`); iniettabile per i test. */
  readonly monotono?: () => number;
}

const INTESTAZIONI = { "content-type": "application/json", "X-HCM-Client": "android" } as const;

const chiaveIdentita = (i: Identita) => `${i.tenantId}/${i.accountId}`;

const accessoVuoto = (avviso: string | null = null, errore: string | null = null) =>
  ({ fase: "accesso", passo: "credenziali", avviso, errore, inCorso: false }) as const;

export class GestoreAccesso {
  private stato: StatoSessione = { fase: "avvio" };
  private readonly ascoltatori = new Set<() => void>();
  private readonly http: typeof fetch;
  private readonly ora: () => number;
  private readonly monotono: () => number;
  private generazione = 0;
  readonly sessione: SessioneMobile;
  private challenge: string | null = null;
  private pulizia: Promise<void> = Promise.resolve();
  private inBackgroundDa: Istante | null = null;
  private identitaCorrente: Identita | null = null;
  private titoloLocale: TitoloLocale | null = null;
  /** 403 dall'handshake (D/A, o altra installazione): nessun titolo e nessuna nuova richiesta in questa sessione. */
  private titoloNonDisponibile = false;
  private handshakeInCorso: Promise<void> | null = null;
  /** `true` solo dopo un handshake riuscito nella connessione corrente (W-OFF-001, V4). */
  private handshakeOk = false;
  /** Cresce a ogni caduta di connessione: un handshake nato prima non può riabilitare l'invio. */
  private connessione = 0;
  private scritture: Promise<void> = Promise.resolve();
  /** Account con revoca non ancora applicata alle voci locali (W-OFF-002): si ritenta, e finché dura non si abilita l'invio. */
  private readonly revocheInSospeso = new Map<string, Identita>();
  /** `device_revoked` dell'ultimo handshake riuscito: solo per il testo della Home. */
  private dispositivoRevocatoNoto = false;
  /** Wipe avviato e non ancora chiuso dall'utente: nessun altro cambio di stato di sessione. */
  private wipeAttivo = false;
  private wipeInCorso: Promise<void> | null = null;
  private flagWipe: FlagWipe | null = null;
  private identitaWipe: Identita | null = null;
  private vistaWipe: VistaWipe = { passo: "in_corso", pendenti: 0, confermato: false, errore: null };

  constructor(private readonly o: OpzioniGestore) {
    this.http = o.fetchImpl ?? globalThis.fetch.bind(globalThis);
    this.ora = o.ora ?? Date.now;
    const perf = (globalThis as { performance?: { now?: () => number } }).performance;
    this.monotono = o.monotono ?? (typeof perf?.now === "function" ? () => perf.now!() : this.ora);
    this.sessione = new SessioneMobile({
      baseUrl: o.baseUrl,
      archivio: o.archivio,
      fetchImpl: this.http,
      suSessioneScaduta: () => this.suScaduta(),
      // Dopo ogni rinnovo riuscito a sessione attiva si ripete l'handshake (quello in volo è condiviso).
      suRinnovo: () => {
        if (this.stato.fase === "attiva") void this.handshake();
      },
      // 403 dispositivo_in_cancellazione su una rotta ordinaria: si rifà l'handshake, che porta wipe="richiesto".
      suDispositivoInCancellazione: (percorso) => {
        if (this.wipeAttivo || rottaDelWipe(percorso) || this.stato.fase !== "attiva") return;
        void this.handshake();
      },
    });
  }

  get corrente(): StatoSessione {
    return this.stato;
  }

  /** `true` se l'ultimo handshake riuscito ha riportato `device_revoked` (revoca amministrativa certa). */
  get dispositivoRevocato(): boolean {
    return this.dispositivoRevocatoNoto;
  }

  iscrivi(ascoltatore: () => void): () => void {
    this.ascoltatori.add(ascoltatore);
    return () => this.ascoltatori.delete(ascoltatore);
  }

  private imposta(stato: StatoSessione): void {
    this.stato = stato;
    for (const a of [...this.ascoltatori]) a();
  }

  /** Il server ha rifiutato il refresh (401): si svuota tutto tranne la coda e si torna all'Accesso. */
  private suScaduta(): void {
    if (this.wipeAttivo) {
      // Durante il wipe la sessione persa non cambia schermata: lo gestisce il wipe (conferma non arrivata).
      this.handshakeOk = false;
      return;
    }
    this.generazione += 1;
    this.handshakeOk = false;
    const precedente = this.identitaCorrente;
    this.identitaCorrente = null;
    this.challenge = null;
    this.dispositivoRevocatoNoto = false;
    this.azzeraTitolo(precedente);
    // Nuovo login = biometria off: la preferenza non passa all'account successivo.
    this.pulizia = Promise.all([
      this.scritture,
      this.o.identita.cancella().catch(() => undefined),
      this.o.biometria.disattiva().catch(() => undefined),
    ]).then(() => undefined);
    this.imposta(accessoVuoto(MSG_SESSIONE_TERMINATA));
  }

  /** Avvio a freddo. */
  async avvia(): Promise<void> {
    this.inBackgroundDa = null;
    // Wipe interrotto: si riprende PRIMA di ogni altra cosa (sblocco, rinnovo, handshake).
    this.flagWipe = await this.leggiFlagWipe();
    const flag = this.flagWipe;
    if (flag !== null && flag.fase !== "ack_perso") {
      const refresh = await this.o.archivio.leggi();
      if (flag.fase === "da_confermare" && refresh === null) {
        // da_confermare senza refresh: di norma l'ack era già stato confermato (le credenziali si cancellano solo
        // dopo). Può venire anche da un 401 sul rinnovo (il refresh è stato cancellato, l'ack forse no): innocuo,
        // perché se il server non l'ha registrato riconsegna il wipe al prossimo handshake. Un arresto fra la
        // cancellazione del refresh e quella dell'identità lascia un'identità orfana: si toglie qui.
        await this.o.identita.cancella().catch(() => undefined);
        await this.cancellaFlagWipe();
      } else {
        this.identitaWipe = this.leggiIdentita(await this.o.identita.leggi());
        return this.avviaWipe(this.identitaWipe, flag);
      }
    }
    const identita = this.leggiIdentita(await this.o.identita.leggi());
    const refresh = await this.o.archivio.leggi();
    if (refresh === null || identita === null) {
      if (refresh !== null) await this.o.archivio.cancella(); // refresh senza identità: stato incoerente
      this.imposta(accessoVuoto());
      return;
    }
    this.identitaCorrente = identita;
    await this.caricaTitolo(identita);
    if (!(await this.bloccoSchermoOk())) {
      this.imposta({ fase: "blocco_schermo", identita, errore: null });
      return;
    }
    if (!(await this.sbloccoSeServe())) return;
    if (this.stato.fase === "sblocco") this.imposta({ fase: "avvio" }); // sbloccato: si prosegue con la verifica
    await this.verifica(identita);
  }

  /** Rinnovo senza password; riusabile come "Riprova verifica". */
  async verifica(identita: Identita | null = this.identitaCorrente): Promise<void> {
    if (identita === null) return;
    const g = this.generazione;
    const ok = await this.sessione.rinnova();
    await this.pulizia;
    if (g !== this.generazione || this.inAccessoOSblocco()) return; // 401 o sblocco in corso
    const biometriaAttiva = await this.biometriaAttiva();
    if (g !== this.generazione || this.inAccessoOSblocco()) return;
    this.imposta({ fase: "attiva", identita, verificata: ok, biometriaAttiva });
    if (ok) await this.handshake();
  }

  private inAccessoOSblocco(): boolean {
    const fase: StatoSessione["fase"] = this.stato.fase;
    return fase === "accesso" || fase === "sblocco";
  }

  /** Solo per l'etichetta della UI: un errore vale `false`. NON usare per decidere lo sblocco. */
  private async biometriaAttiva(): Promise<boolean> {
    try {
      return await this.o.biometria.abilitata();
    } catch {
      return false;
    }
  }

  private leggiIdentita(grezzo: string | null): Identita | null {
    if (grezzo === null) return null;
    try {
      const v = JSON.parse(grezzo) as Partial<Identita>;
      return typeof v.tenantId === "string" && typeof v.accountId === "string"
        ? { tenantId: v.tenantId, accountId: v.accountId }
        : null;
    } catch {
      return null;
    }
  }

  // --- Biometria -----------------------------------------------------------------------------------

  /**
   * `true` se si può proseguire. Se serve e fallisce: login completo, senza toccare il server né la coda.
   * Fail closed: se la preferenza non si legge, si va all'Accesso. `false` anche se la sessione cambia
   * durante l'attesa (401, logout, nuovo login): in quel caso lo stato lo ha già deciso chi l'ha cambiata.
   */
  private async sbloccoSeServe(): Promise<boolean> {
    const g = this.generazione;
    let serve: boolean;
    let illeggibile = false;
    try {
      const abilitata = await this.o.biometria.abilitata();
      serve = serveSblocco({
        abilitata,
        inBackgroundDa: this.inBackgroundDa,
        ora: { sistema: this.ora(), monotono: this.monotono() },
      });
    } catch {
      serve = true; // preferenza illeggibile: non si può escludere che sia attiva
      illeggibile = true;
    }
    if (g !== this.generazione) return false;
    if (!serve) return true;
    this.imposta({ fase: "sblocco" });
    let ok = false;
    try {
      if (illeggibile) throw new Error("preferenza illeggibile"); // niente prompt: l'esito non sarebbe attendibile
      ok = this.o.biometria.disponibile() && (await this.o.biometria.sblocca());
    } catch {
      ok = false;
    }
    if (g !== this.generazione || this.stato.fase !== "sblocco") return false;
    if (ok) return true;
    await this.chiudiLocalmente();
    this.imposta(accessoVuoto(null, MSG_SBLOCCO_FALLITO));
    return false;
  }

  /** Dimentica la sessione sul dispositivo (non la revoca sul server, non tocca la coda). */
  private async chiudiLocalmente(): Promise<void> {
    this.generazione += 1;
    this.handshakeOk = false;
    const precedente = this.identitaCorrente;
    this.identitaCorrente = null;
    this.challenge = null;
    this.dispositivoRevocatoNoto = false;
    this.azzeraTitolo(precedente);
    await this.scritture;
    await this.sessione.dimenticaLocalmente(); // ticket in memoria a null + refresh cancellato, senza server
    await this.o.identita.cancella();
    await this.o.biometria.disattiva().catch(() => undefined);
  }

  suBackground(): void {
    this.inBackgroundDa = { sistema: this.ora(), monotono: this.monotono() };
  }

  /** Ripresa dal background: con biometria attiva e almeno 5 minuti di assenza (o orologio manomesso) serve lo sblocco. */
  async suRipresa(): Promise<void> {
    const s = this.stato;
    if (s.fase !== "attiva") {
      this.inBackgroundDa = null;
      return;
    }
    const g = this.generazione;
    if (!(await this.bloccoSchermoOk())) {
      if (g === this.generazione && this.stato.fase === "attiva") this.imposta({ fase: "blocco_schermo", identita: s.identita, errore: null });
      return;
    }
    if (g !== this.generazione || this.inAccessoOSblocco()) return;
    if (!(await this.sbloccoSeServe())) return;
    if (g !== this.generazione || this.stato.fase !== "sblocco") return;
    this.inBackgroundDa = null;
    this.imposta(s);
  }

  async attivaBiometria(): Promise<boolean> {
    if (this.stato.fase !== "attiva" || !this.o.biometria.disponibile()) return false;
    const g = this.generazione;
    try {
      await this.o.biometria.attiva();
    } catch {
      return false;
    }
    const s = this.stato;
    if (g !== this.generazione || s.fase !== "attiva") {
      await this.o.biometria.disattiva().catch(() => undefined); // la sessione è cambiata: nessuna preferenza residua
      return false;
    }
    this.imposta({ ...s, biometriaAttiva: true });
    return true;
  }

  async disattivaBiometria(): Promise<void> {
    const g = this.generazione;
    await this.o.biometria.disattiva();
    const s = this.stato;
    if (g === this.generazione && s.fase === "attiva") this.imposta({ ...s, biometriaAttiva: false });
  }

  // --- Accesso -------------------------------------------------------------------------------------

  private impostaAccesso(parziale: Partial<Extract<StatoSessione, { fase: "accesso" }>>): void {
    const s = this.stato.fase === "accesso" ? this.stato : accessoVuoto();
    this.imposta({ ...s, ...parziale });
  }

  async accedi(codiceAzienda: string, username: string, password: string): Promise<void> {
    if (this.stato.fase !== "accesso" || this.stato.inCorso) return;
    if (codiceAzienda.trim() === "" || username.trim() === "" || password === "") {
      this.impostaAccesso({ errore: MSG_ACCESSO_NON_RIUSCITO });
      return;
    }
    this.impostaAccesso({ inCorso: true, errore: null, avviso: null });
    const r = await this.chiama("/api/v1/auth/login", {
      company_code: codiceAzienda.trim(),
      username: username.trim(),
      password,
    });
    await this.esaminaEsito(r, MSG_ACCESSO_NON_RIUSCITO);
  }

  async inviaTotp(codice: string): Promise<void> {
    if (this.stato.fase !== "accesso" || this.stato.passo !== "totp" || this.stato.inCorso) return;
    if (this.challenge === null) return this.ricomincia();
    this.impostaAccesso({ inCorso: true, errore: null });
    const r = await this.chiama("/api/v1/auth/totp/verify", { challenge: this.challenge, code: codice.trim() });
    await this.esaminaEsito(r, MSG_TOTP_NON_VALIDO);
  }

  /** Torna al primo passo scartando la sfida. */
  ricomincia(): void {
    this.challenge = null;
    this.imposta(accessoVuoto());
  }

  private async chiama(percorso: string, corpo: unknown): Promise<Response | "rete"> {
    try {
      return await this.http(`${this.o.baseUrl}${percorso}`, {
        method: "POST",
        headers: INTESTAZIONI,
        body: JSON.stringify(corpo),
      });
    } catch {
      return "rete";
    }
  }

  private async esaminaEsito(r: Response | "rete", erroreCredenziali: string): Promise<void> {
    if (r === "rete") return this.impostaAccesso({ inCorso: false, errore: MSG_RETE });
    if (r.status === 429) return this.impostaAccesso({ inCorso: false, errore: MSG_TROPPI_TENTATIVI });
    if (!r.ok) return this.impostaAccesso({ inCorso: false, errore: erroreCredenziali });
    let corpo: Record<string, unknown>;
    try {
      corpo = (await r.json()) as Record<string, unknown>;
    } catch {
      return this.impostaAccesso({ inCorso: false, errore: erroreCredenziali });
    }
    if (corpo["status"] === "totp_required" && typeof corpo["challenge"] === "string") {
      this.challenge = corpo["challenge"];
      return this.impostaAccesso({ inCorso: false, passo: "totp", errore: null });
    }
    if (corpo["status"] === "password_change_required") {
      this.challenge = null; // solo avviso: la sfida non si usa e non si conserva
      return this.impostaAccesso({ inCorso: false, passo: "cambio_password", avviso: MSG_CAMBIO_PASSWORD });
    }
    if (
      corpo["status"] === "authenticated" &&
      typeof corpo["ticket"] === "string" &&
      typeof corpo["refresh_token"] === "string"
    ) {
      return this.completa(corpo["ticket"], corpo["refresh_token"], erroreCredenziali);
    }
    return this.impostaAccesso({ inCorso: false, errore: erroreCredenziali });
  }

  /** Solo qui il ticket entra in memoria e il refresh nell'archivio sicuro; poi si legge l'identità da GET /me. */
  private async completa(ticket: string, refreshToken: string, errore: string): Promise<void> {
    this.generazione += 1; // nuovo login: ogni operazione asincrona precedente è superata
    this.handshakeOk = false;
    const g = this.generazione;
    try {
      await this.sessione.avvia({ ticket, refresh_token: refreshToken });
      const identita = await this.leggiProfilo();
      if (g !== this.generazione) return; // 401 durante la lettura del profilo: l'Accesso è già impostato
      if (identita === null) {
        await this.sessione.esci();
        return this.impostaAccesso({ inCorso: false, errore });
      }
      await this.o.identita.salva(JSON.stringify(identita));
      // Nuovo login = biometria disattiva (P1): la preferenza di un account precedente non si eredita.
      await this.o.biometria.disattiva().catch(() => undefined);
      if (g !== this.generazione) return;
      this.identitaCorrente = identita;
      this.challenge = null;
      this.inBackgroundDa = null;
      await this.caricaTitolo(identita);
      if (g !== this.generazione) return;
      if (!(await this.bloccoSchermoOk())) {
        if (g === this.generazione) this.imposta({ fase: "blocco_schermo", identita, errore: null });
        return;
      }
      if (g !== this.generazione) return;
      this.imposta({ fase: "attiva", identita, verificata: true, biometriaAttiva: false });
      void this.handshake();
    } catch {
      try {
        await this.sessione.esci(); // best effort
      } catch {
        /* si esce comunque */
      }
      if (g !== this.generazione) return;
      this.impostaAccesso({ inCorso: false, errore });
    }
  }

  private async leggiProfilo(): Promise<Identita | null> {
    try {
      const r = await this.sessione.fetch(`${this.o.baseUrl}/api/v1/me`, { headers: { "X-HCM-Client": "android" } });
      if (!r.ok) return null;
      const p = (await r.json()) as { tenant_id?: unknown; account_id?: unknown };
      return typeof p.tenant_id === "string" && typeof p.account_id === "string"
        ? { tenantId: p.tenant_id, accountId: p.account_id }
        : null;
    } catch {
      return null;
    }
  }

  // --- Logout --------------------------------------------------------------------------------------

  /**
   * Esce solo se l'account non ha operazioni in attesa di invio. La coda non si cancella mai.
   * NOTA (scelta provvisoria, da confermare con il titolare): le voci in stato "conflitto" NON contano come
   * pendenti, quindi con soli conflitti il logout è consentito (la coda resta comunque sul dispositivo).
   * W-OFF-002: le voci "da_verificare" (revoca) invece CONTANO (scelta restrittiva): `contaPendenti` le include.
   */
  async esci(): Promise<{ readonly ok: true } | { readonly ok: false; readonly messaggio: string }> {
    const s = this.stato;
    if (s.fase !== "attiva") return { ok: true };
    let pendenti: number;
    try {
      pendenti = await this.o.contaPendenti(s.identita);
    } catch {
      return { ok: false, messaggio: "Non riesco a controllare le operazioni da inviare. Riprova tra poco." };
    }
    if (pendenti > 0 && (this.titolo.stato === "revocato" || this.titolo.stato === "non_disponibile")) {
      return {
        ok: false,
        messaggio: "Su questo telefono ci sono registrazioni che la sede non ha ancora ricevuto, e da qui non possono più partire: chiama la sede.",
      };
    }
    if (pendenti > 0) {
      return {
        ok: false,
        messaggio:
          pendenti === 1
            ? "C'è 1 registrazione non ancora inviata. Con la rete parte da sola, appena la sede risponde: poi puoi uscire."
            : `Ci sono ${pendenti} registrazioni non ancora inviate. Con la rete partono da sole, appena la sede risponde: poi puoi uscire.`,
      };
    }
    await this.sessione.esci();
    await this.chiudiLocalmente();
    this.imposta(accessoVuoto());
    return { ok: true };
  }

  // --- Titolo offline (W-OFF-003 parte 2) -----------------------------------------------------------

  private istanti() {
    return { sistema: this.ora(), monotono: this.monotono() };
  }

  /** Stato del titolo offline dell'account corrente, calcolato sull'ora di adesso. */
  get titolo(): VistaTitolo {
    if (this.titoloNonDisponibile) return { stato: "non_disponibile", scadeIlLocale: null };
    return valutaTitolo(this.titoloLocale, this.istanti());
  }

  /** Vista per la porta del lavoro offline (W-OFF-001). */
  vistaPorta(): VistaPorta {
    return { stato: this.titolo.stato, titolo: this.titoloNonDisponibile ? null : this.titoloLocale };
  }

  istantiCorrenti() {
    return this.istanti();
  }

  /** Ora del server stimata adesso, o `null` senza titolo. */
  oraServerStimata(): number | null {
    return this.titoloLocale === null ? null : oraStimata(this.titoloLocale, this.istanti());
  }

  /** Grant da registrare all'apertura di un'operazione: lo stesso che si presenta al server. */
  grantCorrente(): string | null {
    return grantDaPresentare(this.titoloLocale, this.istanti());
  }

  /** `true` se, nella connessione corrente, un handshake è andato a buon fine. */
  get handshakeRiuscito(): boolean {
    return this.handshakeOk;
  }

  /** La connessione è caduta: servirà un nuovo handshake riuscito prima di ogni invio. */
  suReteAssente(): void {
    this.connessione += 1;
    this.handshakeOk = false;
  }

  /** Attende l'eventuale handshake in corso (non ne avvia uno). */
  async attendiHandshakeInCorso(): Promise<void> {
    await this.handshakeInCorso;
  }

  private notificaTitolo(): void {
    const s = this.stato;
    if (s.fase === "attiva") this.imposta({ ...s }); // stessa sessione: solo per far rileggere `titolo`
  }

  private async caricaTitolo(identita: Identita): Promise<void> {
    this.titoloNonDisponibile = false;
    this.titoloLocale = null;
    if (this.o.titolo === undefined) return;
    try {
      this.titoloLocale = leggiSalvato(await this.o.titolo.archivio.leggi(identita));
    } catch {
      this.titoloLocale = null; // archivio illeggibile: nessun titolo (fail closed)
    }
    // Marcatura rimasta in sospeso prima di un riavvio: si ritenta prima di abilitare l'invio. Flag illeggibile:
    // fail closed (si considera in sospeso; la marcatura è idempotente e non cancella nulla).
    const flag = this.o.titolo.revocaPendente;
    if (flag === undefined) return;
    try {
      if (await flag.leggi(identita)) this.revocheInSospeso.set(chiaveIdentita(identita), identita);
    } catch {
      this.revocheInSospeso.set(chiaveIdentita(identita), identita);
    }
  }

  /** Logout, 401, sblocco fallito: il titolo locale dell'account diventa revocato (in memoria subito, poi su disco). */
  private azzeraTitolo(identita: Identita | null): void {
    const prima = this.titoloLocale;
    this.titoloLocale = null;
    this.titoloNonDisponibile = false;
    const t = this.o.titolo;
    if (t === undefined || identita === null) return;
    this.scritture = this.scritture
      .then(async () => {
        let corrente = prima;
        if (corrente === null) {
          try {
            corrente = leggiSalvato(await t.archivio.leggi(identita));
          } catch {
            corrente = null;
          }
        }
        const rv = revoca(corrente);
        if (rv === null) return;
        await t.archivio.salva(identita, JSON.stringify(rv));
      })
      .catch(async () => {
        await t.archivio.cancella(identita).catch(() => undefined); // meglio nessun titolo che uno non revocato
      });
    // dopo la revoca la vista in memoria resta "assente" per l'account che esce: nessun titolo da mostrare
  }

  /** Alla riconnessione: con sessione non verificata si riprova il rinnovo, altrimenti l'handshake. */
  async suRiconnessione(): Promise<void> {
    const s = this.stato;
    if (s.fase !== "attiva") return;
    if (!s.verificata) return this.verifica();
    await this.handshake();
  }

  /**
   * POST /api/v1/me/sync/handshake. Un solo handshake alla volta. Rete assente o errore del server: nessun
   * cambiamento. 403: "non disponibile" e nessuna ripetizione. Dopo 401/logout/nuovo login (generazione
   * cambiata) non si scrive nulla.
   */
  handshake(): Promise<void> {
    if (this.o.titolo === undefined || this.titoloNonDisponibile || this.wipeAttivo) {
      this.handshakeOk = false;
      return Promise.resolve();
    }
    this.handshakeInCorso ??= this.eseguiHandshake().finally(() => {
      this.handshakeInCorso = null;
    });
    return this.handshakeInCorso;
  }

  /**
   * Applica la revoca alle voci locali dell'account. Il flag su disco si scrive PRIMA (`non_persistita` se non
   * riesce); se la marcatura non riesce resta in sospeso (memoria + disco) e si ritenta.
   */
  private async applicaRevoca(identita: Identita): Promise<"applicata" | "sospesa" | "non_persistita"> {
    const chiave = chiaveIdentita(identita);
    this.revocheInSospeso.set(chiave, identita);
    try {
      await this.o.titolo?.revocaPendente?.imposta(identita);
    } catch {
      return "non_persistita";
    }
    try {
      await this.o.suRevoca?.(identita);
      await this.o.titolo?.revocaPendente?.cancella(identita);
    } catch {
      return "sospesa";
    }
    this.revocheInSospeso.delete(chiave);
    return "applicata";
  }

  /** `true` se per l'account non c'è alcuna revoca in sospeso (o se si riesce ad applicarla adesso). */
  private async revocaApplicata(identita: Identita): Promise<boolean> {
    const chiave = chiaveIdentita(identita);
    return this.revocheInSospeso.has(chiave) ? (await this.applicaRevoca(identita)) === "applicata" : true;
  }

  private async idInstallazione(t: OpzioniTitolo): Promise<string> {
    const esistente = await t.installazione.leggi();
    if (esistente !== null && esistente !== "") return esistente;
    const nuovo = t.nuovoUuid();
    await t.installazione.salva(nuovo);
    return nuovo;
  }

  private async eseguiHandshake(): Promise<void> {
    this.handshakeOk = false; // prima di ogni uscita anticipata: si riconquista solo con un esito positivo
    const t = this.o.titolo;
    const identita = this.identitaCorrente;
    if (t === undefined || identita === null || this.stato.fase !== "attiva") return;
    const g = this.generazione;
    const c = this.connessione;
    let r: Response;
    let presentato: string | null;
    try {
      const idApp = await this.idInstallazione(t);
      presentato = grantDaPresentare(this.titoloLocale, this.istanti());
      r = await this.sessione.fetch(`${this.o.baseUrl}/api/v1/me/sync/handshake`, {
        method: "POST",
        headers: INTESTAZIONI,
        body: JSON.stringify({ app_instance_id: idApp, ...(presentato !== null ? { grant_id: presentato } : {}) }),
      });
    } catch {
      return; // rete assente: stato locale invariato
    }
    if (g !== this.generazione) return;
    if (r.status === 401) {
      // La fetch di sessione ha già tentato un solo rinnovo (e, se rifiutato, suScaduta ha cambiato generazione).
      // Se la generazione è la stessa, il rinnovo non è riuscito (ticket assente) o il server rifiuta comunque la
      // sessione (ticket presente ma 401): sessione terminata, senza ruotare di nuovo il refresh.
      // Regola A: nessuna marcatura (401 non prova una revoca amministrativa); le voci restano in_attesa.
      await this.terminaPerHandshake(g);
      return;
    }
    if (r.status === 403) {
      // Non disponibile: revocato anche su disco (un riavvio offline non lo riporta valido), nessuna ripetizione.
      // Regola A: nessuna marcatura (403 non prova una revoca amministrativa); le voci restano in_attesa.
      this.azzeraTitolo(identita);
      this.titoloNonDisponibile = true;
      await this.scritture;
      this.notificaTitolo();
      return;
    }
    if (r.status === 404 || r.status === 422) {
      // Grant presentato sconosciuto o non valido per il server: non si ripresenta più.
      if (presentato !== null) await this.scrivi(g, identita, scartaGrant(this.titoloLocale, presentato));
      return;
    }
    if (!r.ok) return;
    let risposta;
    try {
      risposta = leggiRisposta(await r.json());
    } catch {
      return;
    }
    if (risposta === null || g !== this.generazione) return;
    if (risposta.wipe === "richiesto") {
      // DEC-43/44: niente titoli nuovi e niente revoca ordinaria; si esegue il wipe e si conferma.
      this.identitaWipe = identita;
      await this.avviaWipe(identita, null);
      return;
    }
    if (this.flagWipe?.fase === "ack_perso") {
      // W4: conferma persa, ma il wipe locale è già stato fatto. Qui wipe=null (il caso "richiesto" è sopra): il
      // server non lo riconsegna, quindi il flusso si chiude senza ripeterlo, con QUALUNQUE device_revoked (dopo
      // DEC-46 il nuovo accesso trova una riga nuova con device_revoked=false).
      await this.cancellaFlagWipe();
    }
    const ora = this.istanti();
    const nuovo = applicaHandshake(this.titoloLocale, risposta, ora, presentato !== null);
    // Regola A: SOLO `device_revoked=true` (200) marca le voci locali, PRIMA di salvare il titolo revocato, così un
    // arresto a metà non lascia voci inviabili con un titolo nuovo. Un grant presentato revocato/assente (anche
    // `superseded` dopo una risposta persa, o sede tolta) revoca solo il titolo locale: il successivo handshake
    // senza titolo presentato porta titoli nuovi e l'invio riparte. La classificazione server è di M06 (V6).
    this.dispositivoRevocatoNoto = risposta.deviceRevoked;
    if (risposta.deviceRevoked) {
      const esito = await this.applicaRevoca(identita);
      if (g !== this.generazione) return;
      if (esito === "non_persistita") {
        // Senza il flag su disco il titolo revocato non si salva: al riavvio l'handshake ripeterebbe la revoca.
        this.notificaTitolo();
        return;
      }
    }
    const applicato = await this.scrivi(g, identita, nuovo);
    // Solo se il titolo è davvero stato salvato e applicato, nella stessa sessione e senza cadute di rete.
    // Se una revoca precedente non è ancora stata applicata alle voci, l'invio resta chiuso finché non riesce.
    if (applicato && g === this.generazione && c === this.connessione && (await this.revocaApplicata(identita)) && (await this.ripristinoApplicato(identita, risposta.ripristino))) {
      if (g === this.generazione && c === this.connessione) this.handshakeOk = true;
    }
    this.notificaTitolo();
  }

  private async ripristinoApplicato(identita: Identita, r: { readonly da: number; readonly a: number } | null): Promise<boolean> {
    if (r === null) return true;
    try {
      await this.o.suRipristino?.(identita, r);
      return true;
    } catch (e) {
      console.error(`hcm_errore_locale dove=ripristino tipo=${e instanceof Error ? e.name : typeof e}`);
      return false;
    }
  }

  /** Il server rifiuta la sessione anche dopo un rinnovo riuscito: stessa uscita del 401 sul rinnovo. */
  private async terminaPerHandshake(g: number): Promise<void> {
    if (g !== this.generazione) return;
    await this.sessione.dimenticaLocalmente();
    if (g !== this.generazione) return;
    this.suScaduta();
  }

  /** Scrittura serializzata: se nel frattempo la sessione è cambiata non si scrive (né in memoria né su disco). */
  private async scrivi(g: number, identita: Identita, nuovo: TitoloLocale | null): Promise<boolean> {
    const t = this.o.titolo;
    if (t === undefined) return false;
    const lavoro = this.scritture.then(async () => {
      if (g !== this.generazione) return false;
      if (nuovo !== null) await t.archivio.salva(identita, JSON.stringify(nuovo));
      if (g !== this.generazione) return false; // 401/logout durante il salvataggio: ci pensa azzeraTitolo
      this.titoloLocale = nuovo;
      this.notificaTitolo();
      return true;
    });
    this.scritture = lavoro.then(() => undefined, () => undefined);
    return lavoro.catch(() => false); // salvataggio fallito: titolo non applicato
  }

  // --- Blocco schermo (DEC-45) -----------------------------------------------------------------------

  /** `false` se il telefono non ha blocco schermo o non si riesce a saperlo (fail closed). */
  private async bloccoSchermoOk(): Promise<boolean> {
    const livello = this.o.bloccoSchermo;
    if (livello === undefined) return true;
    try {
      return valutaBloccoSchermo(await livello()) === "presente";
    } catch {
      return false;
    }
  }

  /** "Ho impostato il blocco schermo": si ricontrolla e, se c'è, si prosegue con la verifica della sessione. */
  async riprovaBloccoSchermo(): Promise<void> {
    const s = this.stato;
    if (s.fase !== "blocco_schermo") return;
    const g = this.generazione;
    const ok = await this.bloccoSchermoOk();
    if (g !== this.generazione || this.stato.fase !== "blocco_schermo") return;
    if (!ok) {
      this.imposta({ ...s, errore: MSG_BLOCCO_SCHERMO_ANCORA_ASSENTE });
      return;
    }
    this.imposta({ fase: "avvio" });
    await this.verifica(s.identita);
  }

  // --- Cancellazione remota (W-SEC-007, DEC-43/44) -----------------------------------------------------

  private async leggiFlagWipe(): Promise<FlagWipe | null> {
    try {
      return (await this.o.wipe?.flag.leggi()) ?? null;
    } catch {
      // Illeggibile: fail closed, come `leggiFlag`. Si riprende la pulizia dall'inizio (idempotente); il server
      // riconsegna comunque il wipe finché non è confermato.
      return { fase: "in_corso" };
    }
  }

  private async cancellaFlagWipe(): Promise<void> {
    try {
      await this.o.wipe?.flag.cancella();
      this.flagWipe = null;
    } catch {
      /* resta: si riprova al prossimo handshake o avvio (idempotente) */
    }
  }

  /** Un solo wipe alla volta. */
  private avviaWipe(identita: Identita | null, flag: FlagWipe | null): Promise<void> {
    this.wipeInCorso ??= this.eseguiWipe(identita, flag).finally(() => {
      this.wipeInCorso = null;
    });
    return this.wipeInCorso;
  }

  private mostraWipe(parziale: Partial<VistaWipe>): void {
    this.vistaWipe = { ...this.vistaWipe, ...parziale };
    this.imposta({ fase: "wipe", vista: this.vistaWipe });
  }

  /** Dimentica la sessione sul telefono, dopo l'ack (o dopo un 401 sull'ack). */
  private async chiudiCredenziali(): Promise<void> {
    await this.sessione.dimenticaLocalmente();
    await this.o.identita.cancella();
    this.identitaCorrente = null;
  }

  /**
   * Passi (tutti idempotenti): flag "in_corso" -> voci non inviate "da_verificare" -> cancella dati -> preferenze ->
   * conta -> flag "da_confermare" -> ack con ritentativi -> credenziali -> flag cancellato. Un errore locale lascia
   * la schermata "riprova" (mai un ack `completo` senza pulizia riuscita).
   */
  private async eseguiWipe(identita: Identita | null, flagIniziale: FlagWipe | null): Promise<void> {
    const w = this.o.wipe;
    const t = this.o.titolo;
    if (w === undefined || t === undefined) return;
    this.wipeAttivo = true;
    this.generazione += 1; // ogni operazione asincrona nata prima è superata
    this.handshakeOk = false;
    this.challenge = null;
    this.titoloLocale = null;
    this.titoloNonDisponibile = false;
    this.revocheInSospeso.clear();
    this.dispositivoRevocatoNoto = true;
    // `ack_perso` è lo stato di un wipe passato: mai riusare esito e conteggio vecchi, la pulizia si rifà sempre.
    let flag = flagIniziale?.fase === "ack_perso" ? null : flagIniziale;
    this.vistaWipe = { passo: "in_corso", pendenti: flag?.pendenti ?? 0, confermato: false, errore: null };
    this.mostraWipe({});
    if (flag === null || flag.fase === "in_corso") {
      try {
        await w.flag.salva({ fase: "in_corso" });
        this.flagWipe = { fase: "in_corso" };
        await w.marcaPendenti();
        await w.cancellaDati(identita);
        await this.o.biometria.disattiva();
        let tenute = await w.contaTenute();
        // Una voce inserita in volo fra marcatura e conteggio resterebbe "in_attesa": si ripete marcatura e conteggio.
        await w.marcaPendenti();
        tenute = Math.max(tenute, await w.contaTenute());
        const e = esitoDaConteggio(tenute);
        flag = { fase: "da_confermare", esito: e.esito, pendenti: e.pendenti };
        await w.flag.salva(flag);
        this.flagWipe = flag;
      } catch {
        this.mostraWipe({ passo: "riprova", errore: MSG_WIPE_ERRORE_LOCALE });
        return;
      }
    }
    if (flag.esito === undefined || flag.pendenti === undefined) {
      this.mostraWipe({ passo: "riprova", errore: MSG_WIPE_ERRORE_LOCALE });
      return;
    }
    this.mostraWipe({ passo: "conferma", pendenti: flag.pendenti });
    let esito;
    try {
      esito = await inviaConferma({
        fetchSessione: this.sessione.fetch,
        baseUrl: this.o.baseUrl,
        appInstanceId: await this.idInstallazione(t),
        esito: flag.esito,
        pendenti: flag.pendenti,
        attendi: w.attendi ?? ((ms) => new Promise<void>((r) => setTimeout(r, ms))),
        ...(w.pause !== undefined ? { pause: w.pause } : {}),
      });
    } catch {
      this.mostraWipe({ passo: "riprova", errore: MSG_WIPE_ERRORE_RETE });
      return;
    }
    try {
      if (esito === "confermato") {
        await this.chiudiCredenziali();
        await w.flag.cancella();
        this.flagWipe = null;
        this.mostraWipe({ passo: "concluso", confermato: true, errore: null });
      } else if (esito === "sessione_persa") {
        // W4: il rinnovo ha preso 401 (ack forse arrivato, risposta persa). Logout locale; l'accesso sarà richiesto
        // alla prossima apertura. Il flag si cancella al primo handshake riuscito con wipe=null.
        const perso: FlagWipe = { ...flag, fase: "ack_perso" };
        await w.flag.salva(perso);
        this.flagWipe = perso;
        await this.chiudiCredenziali();
        this.mostraWipe({ passo: "concluso", confermato: false, errore: null });
      } else {
        this.mostraWipe({ passo: "riprova", errore: esito === "rete" ? MSG_WIPE_ERRORE_RETE : MSG_WIPE_ERRORE_RIFIUTO });
      }
    } catch {
      this.mostraWipe({ passo: "riprova", errore: MSG_WIPE_ERRORE_LOCALE });
    }
  }

  /** "Riprovare" dalla schermata del wipe (pulizia o conferma non riuscite). */
  async riprovaWipe(): Promise<void> {
    const s = this.stato;
    if (s.fase !== "wipe" || s.vista.passo !== "riprova") return;
    await this.avviaWipe(this.identitaWipe, this.flagWipe);
  }

  /** Dalla schermata finale all'Accesso. */
  chiudiWipe(): void {
    const s = this.stato;
    if (s.fase !== "wipe" || s.vista.passo !== "concluso") return;
    this.wipeAttivo = false;
    this.imposta(accessoVuoto());
  }

  /**
   * Frame del WebSocket (non c'è ancora un client nell'app: lo userà la schermata di lavoro). `device_wipe_requested`
   * -> rinnovo e nuovo handshake, NON logout; `session_revoked` e il resto non cambiano nulla qui.
   */
  async suFrameWs(grezzo: unknown): Promise<FrameWs> {
    const tipo = classificaFrame(grezzo);
    if (tipo !== "wipe_richiesto" || this.wipeAttivo || this.stato.fase !== "attiva") return tipo;
    if (await this.sessione.rinnova()) await this.handshake();
    return tipo;
  }
}
