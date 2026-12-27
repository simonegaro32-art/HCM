// Riepilogo delle comunicazioni (W-CHT-007, UI-CHT-01): che cosa aspetta e dove andare. Nessuna misura delle persone: solo ciò che
// serve per lavorare adesso.
import { useEffect, useId, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import type { ContestoHub } from "../hub/contesto";
import type { Conversazione, Elenco } from "./api";
import { TIPO } from "./testi";
import { leggiQuadro, testoErroreUrgenze, type ElencoUrgenze, type Quadro } from "./urgenze";

export function Riepilogo({ ctx, giro, urgenze, suApri }: { ctx: ContestoHub; /** Cambiano a ogni rilettura. */ giro: Elenco; urgenze: ElencoUrgenze | null; suApri(c: Conversazione): void }) {
  const uid = useId();
  const [quadro, setQuadro] = useState<Quadro | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [negato, setNegato] = useState(false);
  useEffect(() => {
    if (negato) return;
    const c = new AbortController();
    leggiQuadro(ctx, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") { setQuadro(e.dati); setErrore(undefined); return; }
      if (e.tipo === "problema" && e.problema.stato === 403) return setNegato(true);
      setErrore(ctx.fallimento(e, "La lettura del riepilogo", testoErroreUrgenze));
    }, () => undefined);
    return () => c.abort();
  }, [ctx, giro, urgenze, negato]);
  if (negato) return <p className="chat-vuota">Scegli una conversazione per leggerla.</p>;
  const nuove = quadro?.conversations.filter((c) => c.unread_count > 0) ?? [];
  return (
    <section className="riquadro-chat" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`}>Riepilogo</h3>
      <Messaggio testo={errore && quadro ? `${errore} Qui sotto vedi il riepilogo di prima.` : errore} />
      {!quadro && !errore && <p role="status">Caricamento del riepilogo…</p>}
      {quadro && (
        <>
          <dl className="riepilogo-chat">
            <div><dt>Urgenze in attesa</dt><dd>{quadro.waiting_count}</dd></div>
            <div><dt>Urgenze in carico</dt><dd>{quadro.in_charge_count}{quadro.mine_count ? ` (${quadro.mine_count} a te)` : ""}</dd></div>
            <div><dt>Urgenze risolte negli ultimi 7 giorni</dt><dd>{quadro.resolved_count}</dd></div>
            <div><dt>Messaggi da leggere</dt><dd>{quadro.unread_count}</dd></div>
          </dl>
          {nuove.length > 0 ? (
            <>
              <h4>Conversazioni da leggere</h4>
              <ul>{nuove.map((c) => <li key={c.id}><button type="button" onClick={() => suApri(c)}>Leggi {c.operator_name}, {TIPO[c.kind].toLowerCase()} ({c.unread_count})</button></li>)}</ul>
              {quadro.unread_conversations > nuove.length && <p>Le altre {quadro.unread_conversations - nuove.length} sono nell'elenco delle conversazioni.</p>}
            </>
          ) : <p>Nessun messaggio da leggere. Scegli una conversazione per rileggerla.</p>}
        </>
      )}
    </section>
  );
}
