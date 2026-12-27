/** Una chiamata al server con un'attesa massima: con una rete pessima non si aspetta per sempre. */
export type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

export const ATTESA_MS = 20_000;
/** Un file da 10 MB con poca rete ci mette molto di più (VALORE PROVVISORIO). */
export const ATTESA_FILE_MS = 180_000;
/** Quanto si aspetta: dipende solo da che cosa si chiede, così vale lo stesso limite qui e nella sessione. */
export const attesaPer = (url: string): number => (/\/api\/v1\/me\/files(\/|\?|$)/.test(url) ? ATTESA_FILE_MS : ATTESA_MS);

const comeJson = (r: Response): Promise<unknown> => r.json().catch(() => null);

/** `null`: nessuna risposta in tempo, vale come senza rete. `corpo`: come si legge la risposta, se non è JSON. */
export async function chiama<T = unknown>(fetch: Fetch, url: string, init: RequestInit, corpo: (r: Response) => Promise<T> = comeJson as (r: Response) => Promise<T>): Promise<{ r: Response; corpo: T } | null> {
  const c = new AbortController();
  let fine: ReturnType<typeof setTimeout> | undefined;
  // la corsa ferma l'attesa anche se è il rinnovo della sessione, dentro `fetch`, a non rispondere
  const scaduta = new Promise<null>((ok) => {
    fine = setTimeout(() => {
      c.abort();
      ok(null);
    }, attesaPer(url));
  });
  const lettura = async () => {
    try {
      const r = await fetch(url, { ...init, signal: c.signal });
      return { r, corpo: await corpo(r) };
    } catch {
      return null;
    }
  };
  try {
    return await Promise.race([lettura(), scaduta]);
  } finally {
    clearTimeout(fine);
  }
}

/**
 * Il `fetch` della sessione con un limite di tempo su OGNI chiamata, rinnovo e controllo dell'accesso compresi: sono promesse
 * condivise, e una sola che non finisce mai fermerebbe tutti gli invii. Il limite vale anche per la lettura del corpo.
 */
export function conLimite(http: typeof fetch, limite: (url: string) => number = attesaPer): typeof fetch {
  return async (input, init) => {
    const c = new AbortController();
    const esterno = init?.signal ?? (typeof input === "object" && "signal" in input ? input.signal : null);
    if (esterno?.aborted) c.abort();
    else esterno?.addEventListener("abort", () => c.abort());
    const scaduta = new Promise<never>((_, no) => {
      setTimeout(() => {
        c.abort();
        no(new TypeError("nessuna risposta in tempo"));
      }, limite(typeof input === "string" ? input : input instanceof URL ? input.href : input.url));
    });
    scaduta.catch(() => undefined); // se la risposta è già arrivata non interessa a nessuno
    return Promise.race([http(input, { ...init, signal: c.signal }), scaduta]);
  };
}
