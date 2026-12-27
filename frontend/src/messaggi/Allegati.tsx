// Scegliere i file da mandare e aprire quelli ricevuti (W-CHT-003, UI-CHT-03). Per ogni file si vede a che punto è; uno in controllo o
// rifiutato non si presenta mai come disponibile.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import type { ContestoHub } from "../hub/contesto";
import type { Esito } from "../operatori/api";
import { ACCETTA, AIUTO_FILE, caricaFile, controllaFile, dimensione, leggiVoci, MASSIMI, nonAmmesso, RICONTROLLO_MS, scaricaFile, testoErroreFile, TESTO_RIFIUTATO, type Caricato, type FileAllegato, type Voce } from "./file";

/** Caricamenti in corso, anche di una pagina intanto chiusa: chi la riapre li aspetta e non li crede persi. */
const inViaggio = new Map<string, Promise<void>>();

export interface Allegati { voci: Voce[]; pronti: boolean; ids: string[]; aggiungi(f: File[]): void; togli(id: string): void; riprova(id: string): void; ricontrolla(): void; svuota(ids: string[]): void }

/** I file di una bozza. `nome`: quale; lo stato sta nelle bozze della sede, così resta cambiando pagina e sparisce uscendo. */
export function useAllegati(ctx: ContestoHub, nome: string): Allegati {
  const { leggiBozza, scriviBozza } = useSede();
  const [voci, setVoci] = useState<Voce[]>(() => leggiVoci(leggiBozza(nome)));
  const viva = useRef(true);
  const contenuti = useRef(new Map<string, File>()); // solo finché la pagina è aperta
  const cambia = useCallback((f: (v: Voce[]) => Voce[]) => {
    const nuove = f(leggiVoci(leggiBozza(nome)));
    scriviBozza(nome, nuove.length ? JSON.stringify(nuove) : "");
    if (viva.current) setVoci(nuove);
  }, [leggiBozza, scriviBozza, nome]);
  const segna = useCallback((id: string, x: Omit<Voce, "id" | "nome" | "byte">) => cambia((v) => v.map((y) => (y.id === id ? { id, nome: y.nome, byte: y.byte, ...x } : y))), [cambia]);
  const arrivato = useCallback((id: string, e: Esito<Caricato>) => {
    if (e.tipo === "ok") segna(id, e.dati.state === "pronto" ? { stato: "pronto" } : e.dati.state === "in_verifica" ? { stato: "verifica" } : { stato: "errore", errore: TESTO_RIFIUTATO });
    else {
      const errore = ctx.fallimento(e, "Il caricamento", testoErroreFile);
      if (e.tipo !== "scaduta") segna(id, { stato: "errore", errore, riprova: e.tipo === "rete" || e.problema.stato >= 500 || e.problema.stato === 400 || e.problema.code === "troppi_file_in_attesa" });
    }
  }, [ctx, segna]);
  const manda = useCallback((id: string, file: File) => {
    const corsa = caricaFile(ctx, id, file.name, file).catch(() => ({ tipo: "rete" }) as const).then((e) => { inViaggio.delete(id); arrivato(id, e); });
    inViaggio.set(id, corsa);
  }, [ctx, arrivato]);
  const chiedi = useCallback((id: string, segnale?: AbortSignal) => controllaFile(ctx, id, segnale).then((e) => {
    if (segnale?.aborted) return;
    // non c'è, o è scaduto perché mai mandato: il contenuto non l'abbiamo più, va scelto di nuovo
    if (e.tipo === "problema" && e.problema.stato === 404) segna(id, { stato: "errore", errore: "Errore: il file non è arrivato, o è passato troppo tempo. Toglilo e aggiungilo di nuovo." });
    // senza rete: uno in controllo resta com'è e si richiede fra poco; uno «in caricamento» non lo richiederebbe nessuno
    else if (e.tipo !== "rete" || leggiVoci(leggiBozza(nome)).find((v) => v.id === id)?.stato === "carico") arrivato(id, e);
  }, () => undefined), [ctx, segna, arrivato, leggiBozza, nome]);

  useEffect(() => {
    viva.current = true;
    // tornati sulla pagina: quelli che erano in viaggio
    for (const v of leggiVoci(leggiBozza(nome))) {
      if (v.stato !== "carico") continue;
      const corsa = inViaggio.get(v.id);
      if (corsa) void corsa.then(() => { if (viva.current) setVoci(leggiVoci(leggiBozza(nome))); });
      else void chiedi(v.id);
    }
    return () => { viva.current = false; };
  }, []);
  const inVerifica = voci.filter((v) => v.stato === "verifica").map((v) => v.id).join();
  useEffect(() => {
    if (!inVerifica) return;
    const c = new AbortController();
    const t = setInterval(() => { for (const id of inVerifica.split(",")) void chiedi(id, c.signal); }, RICONTROLLO_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [inVerifica, chiedi]);

  return {
    voci,
    pronti: voci.every((v) => v.stato === "pronto"),
    ids: voci.map((v) => v.id),
    aggiungi(file) {
      const nuove = file.map((f): Voce => {
        const errore = nonAmmesso(f);
        const id = crypto.randomUUID();
        if (!errore) contenuti.current.set(id, f);
        return { id, nome: f.name, byte: f.size, ...(errore ? { stato: "errore", errore } : { stato: "carico" }) };
      });
      cambia((v) => [...v, ...nuove]);
      for (const v of nuove) if (v.stato === "carico") manda(v.id, contenuti.current.get(v.id)!);
    },
    togli(id) { contenuti.current.delete(id); cambia((v) => v.filter((x) => x.id !== id)); },
    riprova(id) {
      const f = contenuti.current.get(id);
      segna(id, { stato: "carico" });
      if (f) manda(id, f);
      else void chiedi(id);
    },
    ricontrolla() { for (const v of leggiVoci(leggiBozza(nome))) if (v.stato === "pronto") void chiedi(v.id); },
    svuota(ids) { cambia((v) => v.filter((x) => !ids.includes(x.id))); },
  };
}

const STATO: Record<Exclude<Voce["stato"], "errore">, string> = { carico: "Caricamento in corso…", verifica: "Controllo antivirus in corso: si può mandare quando finisce.", pronto: "Pronto" };

export function ScegliFile({ a, fermo, puo }: { a: Allegati; /** Durante l'invio. */ fermo: boolean; /** PER-051. Senza, si possono solo togliere quelli già scelti. */ puo: boolean }) {
  const uid = useId();
  const scelta = useRef<HTMLInputElement>(null);
  const [troppi, setTroppi] = useState(false);
  if (!puo && !a.voci.length) return null;
  return (
    <div className="campo">
      <label htmlFor={`${uid}-f`}>Allegati (facoltativi)</label>
      <input id={`${uid}-f`} ref={scelta} type="file" multiple accept={ACCETTA} disabled={!puo || fermo || a.voci.length >= MASSIMI} aria-describedby={`${uid}-a`}
        onChange={(e) => {
          const file = [...(e.target.files ?? [])];
          e.target.value = ""; // lo stesso file si può scegliere di nuovo
          const posti = MASSIMI - a.voci.length;
          setTroppi(file.length > posti);
          if (file.length) a.aggiungi(file.slice(0, posti));
        }} />
      <p id={`${uid}-a`} className="aiuto">{AIUTO_FILE}</p>
      <Messaggio testo={puo ? undefined : "Attenzione: non puoi più allegare file. Togli quelli scelti per inviare il testo."} />
      <Messaggio testo={troppi ? "Attenzione: al più 5 allegati. Gli altri non sono stati aggiunti." : undefined} />
      {a.voci.length > 0 && (
        <ul className="allegati" aria-label="File da mandare">
          {a.voci.map((v) => (
            <li key={v.id}>
              <span><strong>{v.nome}</strong> ({dimensione(v.byte)})</span>
              <span role="status">{v.stato === "errore" ? v.errore : STATO[v.stato]}</span>
              <span className="azioni">
                {v.riprova && <button type="button" disabled={fermo} aria-label={`Riprova ${v.nome}`} onClick={() => a.riprova(v.id)}>Riprova</button>}
                <button type="button" disabled={fermo} aria-label={`Togli ${v.nome}`} onClick={() => { a.togli(v.id); setTroppi(false); scelta.current?.focus(); }}>Togli</button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** I file di un messaggio o di un annuncio. Si scaricano solo quando si chiede di aprirli. */
export function ElencoFile({ ctx, file, puo }: { ctx: ContestoHub; file: FileAllegato[]; /** PER-051. */ puo: boolean }) {
  if (!file.length) return null;
  return <ul className="allegati" aria-label="Allegati">{file.map((f) => <Ricevuto key={f.id} ctx={ctx} f={f} puo={puo} />)}</ul>;
}

function Ricevuto({ ctx, f, puo }: { ctx: ContestoHub; f: FileAllegato; puo: boolean }) {
  const [carica, setCarica] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [url, setUrl] = useState<string | undefined>(); // la foto aperta
  const corsa = useRef<AbortController | null>(null);
  useEffect(() => () => corsa.current?.abort(), []);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const foto = f.media_type.startsWith("image/");
  const pdf = f.media_type === "application/pdf";
  async function apri(salva: boolean) {
    if (carica) return;
    setCarica(true);
    setErrore(undefined);
    const c = new AbortController();
    corsa.current = c;
    const e = await scaricaFile(ctx, f.id, c.signal).catch(() => null);
    if (c.signal.aborted) return;
    setCarica(false);
    if (!e || e.tipo !== "ok") return setErrore(ctx.fallimento(e ?? { tipo: "rete" }, "Lo scaricamento", testoErroreFile));
    const u = URL.createObjectURL(new Blob([e.dati], { type: f.media_type })); // il tipo è quello controllato dal server
    if (foto && !salva) return setUrl(u);
    if (salva || !pdf || !window.open(u, "_blank")) { // il browser può vietare la scheda nuova
      const a = document.createElement("a");
      a.href = u;
      a.download = f.name;
      a.rel = "noopener";
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
    setTimeout(() => URL.revokeObjectURL(u), 60_000); // la scheda nuova deve fare in tempo a leggerlo
  }
  const verbo = url ? "Nascondi" : foto ? "Mostra" : "Apri";
  return (
    <li>
      <span><strong>{f.name}</strong> ({dimensione(f.size_bytes)})</span>
      {puo && (
        <span className="azioni">
          {(foto || pdf) && <button type="button" aria-label={`${verbo} ${f.name}`} {...(foto ? { "aria-expanded": !!url } : {})} onClick={() => (url ? setUrl(undefined) : void apri(false))}>{verbo}</button>}
          <button type="button" aria-label={`Scarica ${f.name}`} onClick={() => void apri(true)}>Scarica</button>
          {carica && <span role="status">Caricamento…</span>}
        </span>
      )}
      <Messaggio testo={errore} />
      {url && <img src={url} alt={`Foto ${f.name}`} />}
    </li>
  );
}
