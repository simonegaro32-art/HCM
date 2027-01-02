// I file di un calcolo (W-REP-007, DEC-207): PDF, Excel e CSV con gli stessi numeri, perché escono dallo stesso risultato.
import { useEffect, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { TESTO_RETE } from "../richieste/testi";
import { FORMATI, scarica, testoErroreFile, type Formato } from "./reportApi";

interface Props {
  client: Client; tenantId: string; sessioneScaduta: () => void; calcolo: { id: string; da: string; dopo: string };
  /** Il formato di chi l'ha chiesto, messo per primo. */ primo?: Formato | undefined;
  /** Distingue i pulsanti quando i report sono più di uno. */ nome?: string;
}
export default function Scarica({ client, tenantId, sessioneScaduta, calcolo, primo, nome }: Props) {
  const [quale, setQuale] = useState<Formato | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const viva = useRef(true);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const formati = [...FORMATI].sort((a, b) => Number(b.valore === primo) - Number(a.valore === primo));

  async function prendi(f: Formato) {
    if (quale) return;
    setQuale(f);
    setErrore(undefined);
    const r = await scarica(client, tenantId, calcolo, f);
    if (!viva.current) return;
    setQuale(null);
    if (r.tipo === "scaduta") return sessioneScaduta();
    if (r.tipo !== "ok") setErrore(r.tipo === "rete" ? TESTO_RETE("Lo scaricamento") : testoErroreFile(r.problema));
  }
  return (
    <>
      <div className="azioni">
        {formati.map((f) => <button key={f.valore} type="button" disabled={quale !== null} {...(nome ? { "aria-label": `Scarica ${f.testo}: ${nome}` } : {})} onClick={() => void prendi(f.valore)}>{quale === f.valore ? "Scaricamento…" : `Scarica ${f.testo}`}</button>)}
      </div>
      <Messaggio testo={errore} />
    </>
  );
}
