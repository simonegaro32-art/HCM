/**
 * Sessione dell'app Android (W-SEC-004; HCM-08 API-006). Logica pura, testabile senza dispositivo.
 *
 * Il ticket (15 minuti) resta in memoria; il refresh token sta SOLO nell'archivio sicuro del dispositivo
 * (Android Keystore, `WHEN_UNLOCKED_THIS_DEVICE_ONLY`): mai in log, URL o archivio comune. Un solo rinnovo
 * alla volta (mutex): le richieste che ricevono 401 aspettano lo stesso rinnovo e riprovano UNA volta.
 * Il rinnovo ruota il refresh: il nuovo si salva PRIMA di usare il ticket (il server accetta il vecchio per
 * 60 s, ma un salvataggio perso oltre la grazia revoca la sessione per sospetto riuso).
 */

import { eInCancellazione } from "./wipe-pura";

export interface ArchivioRefresh {
  leggi(): Promise<string | null>;
  salva(refresh: string): Promise<void>;
  cancella(): Promise<void>;
}

export interface EsitoRinnovo {
  ticket: string;
  refresh_token: string;
}

export interface OpzioniSessioneMobile {
  baseUrl: string;
  archivio: ArchivioRefresh;
  fetchImpl?: typeof fetch;
  /** Chiamata quando il server rifiuta il refresh (401): serve un nuovo accesso. */
  suSessioneScaduta?: () => void;
  /** Chiamata dopo ogni rinnovo riuscito (refresh nuovo già salvato). */
  suRinnovo?: () => void;
  /**
   * Chiamata quando una rotta risponde 403 `dispositivo_in_cancellazione` (DEC-43): serve rifare l'handshake,
   * che porta `wipe="richiesto"`. Riceve il percorso della richiesta.
   */
  suDispositivoInCancellazione?: (percorso: string) => void;
}

export class SessioneMobile {
  private ticket: string | null = null;
  private inCorso: Promise<boolean> | null = null;
  private readonly http: typeof fetch;

  constructor(private readonly o: OpzioniSessioneMobile) {
    this.http = o.fetchImpl ?? globalThis.fetch.bind(globalThis);
  }

  /** Dopo un accesso completato: ticket in memoria, refresh nell'archivio sicuro. */
  async avvia(esito: EsitoRinnovo): Promise<void> {
    await this.o.archivio.salva(esito.refresh_token);
    this.ticket = esito.ticket;
  }

  get autenticata(): boolean {
    return this.ticket !== null;
  }

  /** Un solo rinnovo alla volta. `false` se manca il refresh, il server lo rifiuta o la rete e assente. */
  rinnova(): Promise<boolean> {
    this.inCorso ??= this.eseguiRinnovo().finally(() => {
      this.inCorso = null;
    });
    return this.inCorso;
  }

  private async eseguiRinnovo(): Promise<boolean> {
    const refresh = await this.o.archivio.leggi();
    if (refresh === null) return false;
    let risposta: Response;
    try {
      risposta = await this.http(`${this.o.baseUrl}/api/v1/auth/refresh`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh }),
      });
    } catch {
      return false; // rete assente: la sessione non si butta, si riprova alla richiesta successiva
    }
    if (risposta.status === 401) {
      this.ticket = null;
      await this.o.archivio.cancella();
      this.o.suSessioneScaduta?.();
      return false;
    }
    if (!risposta.ok) return false;
    const corpo = (await risposta.json()) as Partial<EsitoRinnovo>;
    if (typeof corpo.ticket !== "string" || typeof corpo.refresh_token !== "string") return false;
    await this.o.archivio.salva(corpo.refresh_token); // prima il refresh nuovo, poi il ticket
    this.ticket = corpo.ticket;
    this.o.suRinnovo?.();
    return true;
  }

  /** `fetch` con il ticket Bearer; su 401 un solo rinnovo condiviso e un solo nuovo tentativo. */
  readonly fetch: typeof fetch = async (input, init) => {
    // Il percorso si calcola PRIMA dell'invio: un Request con corpo, una volta usato, non si può ricostruire.
    const percorso = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url).pathname;
    const r = await this.fetchConRinnovo(input, init);
    if (r.status === 403 && this.o.suDispositivoInCancellazione !== undefined && (await eInCancellazione(r))) {
      this.o.suDispositivoInCancellazione(percorso);
    }
    return r;
  };

  private readonly fetchConRinnovo: typeof fetch = async (input, init) => {
    const richiesta = new Request(input, init);
    const copia = richiesta.clone();
    const prima = await this.http(this.conTicket(richiesta));
    if (prima.status !== 401 || new URL(richiesta.url).pathname.startsWith("/api/v1/auth/")) return prima;
    if (!(await this.rinnova())) return prima;
    return this.http(this.conTicket(copia));
  };

  private conTicket(r: Request): Request {
    const intestazioni = new Headers(r.headers);
    if (this.ticket !== null) intestazioni.set("Authorization", `Bearer ${this.ticket}`);
    return new Request(r, { headers: intestazioni });
  }

  /**
   * Chiusura solo locale: ticket in memoria a null e refresh cancellato. Nessuna chiamata al server
   * (non revoca la sessione lato server): usata quando lo sblocco locale fallisce.
   */
  async dimenticaLocalmente(): Promise<void> {
    this.ticket = null;
    await this.o.archivio.cancella();
  }

  /** Logout: revoca la sessione sul server (anche col ticket scaduto, grazie al refresh) e svuota tutto. */
  async esci(): Promise<void> {
    const refresh = await this.o.archivio.leggi();
    try {
      await this.http(`${this.o.baseUrl}/api/v1/auth/logout`, {
        method: "POST",
        headers: {
          "content-type": "application/json",
          ...(this.ticket !== null ? { Authorization: `Bearer ${this.ticket}` } : {}),
        },
        body: JSON.stringify(refresh !== null ? { refresh_token: refresh } : {}),
      });
    } catch {
      /* la revoca sul server si ripete al prossimo avvio online; localmente si esce comunque */
    }
    this.ticket = null;
    await this.o.archivio.cancella();
  }
}
