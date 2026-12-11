/**
 * Logo e nome dell'azienda nell'app (W-CFG-005, REQ-CFG-005). Logica pura: rete e archivio sono iniettati, nessun
 * modulo nativo. Dopo l'accesso si legge `GET T/branding` e, se c'è un logo, `GET T/branding/logo`; una copia
 * (nome, impronta e immagine) resta nel DB locale cifrato per l'uso offline e si aggiorna solo quando l'impronta
 * cambia. Si cancella col wipe e con l'uscita, come gli altri dati dell'azienda. Nessuna palette per azienda.
 * Il server è autoritativo: l'app non decide nulla, mostra ciò che il server ha dato; senza rete mostra l'ultima copia.
 */

/** Limite del contratto (TBD-23): oltre, il file non è un logo valido e non si salva. */
export const MAX_LOGO_BYTE = 262_144;

export interface MarchioLocale {
  /** Nome da mostrare (quello scelto dall'azienda, altrimenti il nome di registro). */
  readonly nome: string;
  /** Impronta SHA-256 del logo come la dà il server; `null` = nessun logo. */
  readonly hash: string | null;
  /** Immagine PNG in base64 (per un data URI); `null` = nessun logo. */
  readonly logoBase64: string | null;
}

export interface ArchivioMarchio {
  leggi(tenantId: string): Promise<MarchioLocale | null>;
  salva(tenantId: string, marchio: MarchioLocale): Promise<void>;
  /** Cancella la copia di TUTTE le aziende (wipe e uscita). */
  cancellaTutto(): Promise<void>;
}

/** Risposta di `GET T/branding` (solo i campi che servono). */
export interface RispostaMarchio {
  readonly display_name: string;
  readonly has_logo: boolean;
  readonly logo_sha256: string | null;
}

/** Rete iniettata: `"rete"` = non raggiungibile; `"errore"` = il server ha risposto in modo inatteso o ha negato. */
export interface ReteMarchio {
  leggiMarchio(tenantId: string): Promise<RispostaMarchio | "rete" | "errore">;
  scaricaLogo(tenantId: string): Promise<Uint8Array | "rete" | "errore">;
}

const ALFABETO = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/** Base64 senza dipendenze (nessuna libreria, nessun `btoa` da supporre). */
export function base64(byte: Uint8Array): string {
  let fuori = "";
  for (let i = 0; i < byte.length; i += 3) {
    const a = byte[i] ?? 0;
    const b = byte[i + 1] ?? 0;
    const c = byte[i + 2] ?? 0;
    const n = (a << 16) | (b << 8) | c;
    fuori += ALFABETO[(n >> 18) & 63]! + ALFABETO[(n >> 12) & 63]!;
    fuori += i + 1 < byte.length ? ALFABETO[(n >> 6) & 63]! : "=";
    fuori += i + 2 < byte.length ? ALFABETO[n & 63]! : "=";
  }
  return fuori;
}

const FIRMA_PNG = [137, 80, 78, 71, 13, 10, 26, 10];

/** Controllo minimo prima di salvare: firma PNG e dimensione. La validazione vera l'ha già fatta il server. */
export function sembraPng(byte: Uint8Array): boolean {
  return byte.length > FIRMA_PNG.length && byte.length <= MAX_LOGO_BYTE && FIRMA_PNG.every((v, i) => byte[i] === v);
}

/** Data URI da dare a `Image`; `null` se non c'è un logo. */
export function sorgenteLogo(m: MarchioLocale | null): string | null {
  return m?.logoBase64 ? `data:image/png;base64,${m.logoBase64}` : null;
}

const uguali = (a: MarchioLocale, b: MarchioLocale) => a.nome === b.nome && a.hash === b.hash && a.logoBase64 === b.logoBase64;

/**
 * Allinea la copia locale al server e ritorna ciò che l'app deve mostrare.
 * - Senza rete, o con una risposta inattesa: resta la copia locale (uso offline), senza cancellare nulla.
 * - L'immagine si scarica solo se l'impronta è nuova o manca l'immagine locale.
 * - Se l'impronta è nuova e il download fallisce, si salva il solo nome: mai il logo vecchio sotto l'impronta nuova.
 */
export async function aggiornaMarchio(tenantId: string, archivio: ArchivioMarchio, rete: ReteMarchio): Promise<MarchioLocale | null> {
  const locale = await archivio.leggi(tenantId).catch(() => null);
  const r = await rete.leggiMarchio(tenantId);
  if (r === "rete" || r === "errore") return locale;
  const nome = r.display_name.trim();
  if (nome === "") return locale; // risposta incoerente: non si sostituisce una copia buona con una vuota
  const hash = r.has_logo && r.logo_sha256 ? r.logo_sha256 : null;

  let nuovo: MarchioLocale;
  if (hash === null) nuovo = { nome, hash: null, logoBase64: null };
  else if (locale !== null && locale.hash === hash && locale.logoBase64 !== null) nuovo = { nome, hash, logoBase64: locale.logoBase64 };
  else {
    const byte = await rete.scaricaLogo(tenantId);
    nuovo = typeof byte !== "string" && sembraPng(byte) ? { nome, hash, logoBase64: base64(byte) } : { nome, hash: null, logoBase64: null };
  }
  if (locale === null || !uguali(locale, nuovo)) await archivio.salva(tenantId, nuovo);
  return nuovo;
}

/** Rete vera: `fetch` con la sessione (ticket Bearer e un solo rinnovo), mai verso un host diverso dal server HCM. */
export function reteMarchioHttp(baseUrl: string, http: typeof fetch): ReteMarchio {
  const intestazioni = { "X-HCM-Client": "android" };
  const radice = (t: string) => `${baseUrl}/api/v1/tenants/${encodeURIComponent(t)}/branding`;
  return {
    async leggiMarchio(t) {
      try {
        const r = await http(radice(t), { headers: intestazioni });
        if (!r.ok) return "errore";
        const j = (await r.json()) as Partial<RispostaMarchio>;
        if (typeof j.display_name !== "string" || typeof j.has_logo !== "boolean") return "errore";
        return { display_name: j.display_name, has_logo: j.has_logo, logo_sha256: typeof j.logo_sha256 === "string" ? j.logo_sha256 : null };
      } catch {
        return "rete";
      }
    },
    async scaricaLogo(t) {
      try {
        const r = await http(`${radice(t)}/logo`, { headers: intestazioni });
        if (!r.ok) return "errore";
        return new Uint8Array(await r.arrayBuffer());
      } catch {
        return "rete";
      }
    },
  };
}

/** Archivio in memoria per i test. */
export class ArchivioMarchioMemoria implements ArchivioMarchio {
  readonly righe = new Map<string, MarchioLocale>();
  async leggi(t: string) {
    return this.righe.get(t) ?? null;
  }
  async salva(t: string, m: MarchioLocale) {
    this.righe.set(t, m);
  }
  async cancellaTutto() {
    this.righe.clear();
  }
}
