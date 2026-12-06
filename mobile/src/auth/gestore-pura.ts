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
import { type Biometria, type Istante, serveSblocco } from "./biometria-pura";
import { SessioneMobile, type ArchivioRefresh } from "./sessione-pura";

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
  readonly fetchImpl?: typeof fetch;
  readonly ora?: () => number;
  /** Tempo monotono in ms (default `performance.now`, se assente `ora`); iniettabile per i test. */
  readonly monotono?: () => number;
}

const INTESTAZIONI = { "content-type": "application/json", "X-HCM-Client": "android" } as const;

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
    });
  }

  get corrente(): StatoSessione {
    return this.stato;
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
    this.generazione += 1;
    this.identitaCorrente = null;
    this.challenge = null;
    // Nuovo login = biometria off: la preferenza non passa all'account successivo.
    this.pulizia = Promise.all([
      this.o.identita.cancella().catch(() => undefined),
      this.o.biometria.disattiva().catch(() => undefined),
    ]).then(() => undefined);
    this.imposta(accessoVuoto(MSG_SESSIONE_TERMINATA));
  }

  /** Avvio a freddo. */
  async avvia(): Promise<void> {
    this.inBackgroundDa = null;
    const identita = this.leggiIdentita(await this.o.identita.leggi());
    const refresh = await this.o.archivio.leggi();
    if (refresh === null || identita === null) {
      if (refresh !== null) await this.o.archivio.cancella(); // refresh senza identità: stato incoerente
      this.imposta(accessoVuoto());
      return;
    }
    this.identitaCorrente = identita;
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
    this.identitaCorrente = null;
    this.challenge = null;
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
      this.imposta({ fase: "attiva", identita, verificata: true, biometriaAttiva: false });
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
    if (pendenti > 0) {
      return {
        ok: false,
        messaggio:
          pendenti === 1
            ? "C'è 1 operazione non ancora inviata. Collega il telefono alla rete e sincronizza prima di uscire."
            : `Ci sono ${pendenti} operazioni non ancora inviate. Collega il telefono alla rete e sincronizza prima di uscire.`,
      };
    }
    await this.sessione.esci();
    await this.chiudiLocalmente();
    this.imposta(accessoVuoto());
    return { ok: true };
  }
}
