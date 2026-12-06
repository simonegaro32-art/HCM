// Sessione del client web (W-SEC-004; HCM-08 API-006). Ticket e refresh vivono solo nei cookie HttpOnly
// (`__Host-hcm_at`, `__Host-hcm_rt`): il JavaScript non li vede mai. Ogni richiesta porta le credenziali
// same-origin, l'intestazione `X-HCM-Client: web` e, sulle richieste che modificano, `X-CSRF-Token` letto
// dal cookie leggibile `__Host-hcm_csrf`. Un solo rinnovo alla volta: le richieste che ricevono 401
// aspettano lo stesso rinnovo e poi riprovano UNA volta (il server accetta il refresh precedente per 60 s,
// ma un secondo rinnovo concorrente non e mai necessario).

export const COOKIE_CSRF = "__Host-hcm_csrf";
const METODI_SICURI = new Set(["GET", "HEAD", "OPTIONS"]);

export type LeggiCookie = (nome: string) => string | undefined;

export function cookieDelDocumento(nome: string): string | undefined {
  const parti = (typeof document === "undefined" ? "" : document.cookie).split("; ");
  const trovato = parti.find((p) => p.startsWith(`${nome}=`));
  return trovato ? decodeURIComponent(trovato.slice(nome.length + 1)) : undefined;
}

export const NOME_LUCCHETTO = "hcm-refresh";

/** Esegue `azione` in esclusiva fra le schede dello stesso browser (Web Locks); senza `navigator.locks` si
 * ricade sul solo mutex in memoria della scheda, e il server tollera il rinnovo concorrente in ritardo. */
export type LucchettoFraSchede = <T>(azione: () => Promise<T>) => Promise<T>;

export function lucchettoDelBrowser(): LucchettoFraSchede | undefined {
  const locks = typeof navigator === "undefined" ? undefined : navigator.locks;
  if (!locks) return undefined;
  return <T>(azione: () => Promise<T>) => locks.request(NOME_LUCCHETTO, azione) as Promise<T>;
}

export interface OpzioniSessione {
  baseUrl: string;
  fetchImpl?: typeof fetch;
  leggiCookie?: LeggiCookie;
  /** Lucchetto fra schede per il rinnovo (predefinito: `navigator.locks` se esiste). */
  lucchetto?: LucchettoFraSchede;
  /** Chiamata quando il rinnovo fallisce (401/403): l'interfaccia riporta all'accesso. */
  suSessioneScaduta?: () => void;
  /** Attesa prima del nuovo tentativo di rinnovo dopo un 401, senza lucchetto fra schede (predefinito 300 ms). */
  attesaRitentativoMs?: number;
}

export interface SessioneWeb {
  /** `fetch` compatibile con openapi-fetch: credenziali, CSRF e un solo rinnovo con un solo nuovo tentativo. */
  fetch: typeof fetch;
  /** Rinnovo esplicito (single-flight). `true` se la sessione e stata rinnovata. */
  rinnova(): Promise<boolean>;
  /** Logout: revoca la sessione e cancella i cookie. Idempotente. */
  esci(): Promise<void>;
}

export function creaSessioneWeb(opzioni: OpzioniSessione): SessioneWeb {
  const base = (opzioni.fetchImpl ?? globalThis.fetch).bind(globalThis);
  const leggi = opzioni.leggiCookie ?? cookieDelDocumento;
  const lucchetto = opzioni.lucchetto ?? lucchettoDelBrowser();
  let inCorso: Promise<boolean> | null = null;

  async function invia(richiesta: Request): Promise<Response> {
    const intestazioni = new Headers(richiesta.headers);
    intestazioni.set("X-HCM-Client", "web");
    if (!METODI_SICURI.has(richiesta.method.toUpperCase())) {
      const csrf = leggi(COOKIE_CSRF);
      if (csrf) intestazioni.set("X-CSRF-Token", csrf);
    }
    return base(new Request(richiesta, { headers: intestazioni, credentials: "same-origin" }));
  }

  function rinnova(): Promise<boolean> {
    inCorso ??= (async () => {
      try {
        const tenta = () => invia(new Request(`${opzioni.baseUrl}/api/v1/auth/refresh`, { method: "POST" }));
        const unico = async () => {
          let r = await tenta();
          // Senza lucchetto fra schede un rinnovo concorrente in ritardo puo ricevere 401 senza che la sessione
          // sia finita (l'altra scheda ha gia ruotato il refresh e il cookie e nuovo): si riprova UNA volta.
          if (r.status === 401 && !lucchetto) {
            await new Promise((ok) => setTimeout(ok, opzioni.attesaRitentativoMs ?? 300));
            r = await tenta();
          }
          // Solo il 401 riporta all'accesso: un 403 (Origin o CSRF) o un 5xx non sono una sessione finita.
          if (r.status === 401) opzioni.suSessioneScaduta?.();
          return r.ok;
        };
        return await (lucchetto ? lucchetto(unico) : unico());
      } catch {
        return false; // rete assente: la sessione non si butta, si riprova alla richiesta successiva
      } finally {
        inCorso = null;
      }
    })();
    return inCorso;
  }

  const fetchSessione: typeof fetch = async (input, init) => {
    const richiesta = new Request(input, init);
    const copia = richiesta.clone(); // il corpo si consuma al primo invio
    const percorso = new URL(richiesta.url).pathname;
    const risposta = await invia(richiesta);
    if (risposta.status !== 401 || percorso.startsWith("/api/v1/auth/")) return risposta;
    if (!(await rinnova())) return risposta;
    return invia(copia); // un solo nuovo tentativo: mai cicli di rinnovo
  };

  async function esci(): Promise<void> {
    try {
      await invia(new Request(`${opzioni.baseUrl}/api/v1/auth/logout`, { method: "POST" }));
    } catch {
      /* idempotente: se la rete manca, i cookie scadono comunque */
    }
  }

  return { fetch: fetchSessione, rinnova, esci };
}
