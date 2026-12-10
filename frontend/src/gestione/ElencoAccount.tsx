// Elenco degli account gestibili (UI-ADM-01): stato filtrato dal server, ricerca sugli account gia caricati.
// Il server decide cosa si vede: l'hub mostra solo cio che restituisce. Usato anche da «Permessi e deleghe».
import { useCallback, useEffect, useRef, useState } from "react";
import type { Client } from "../api/client";
import { elencoAccount, type AccountPubblico, type StatoAccount } from "../api/gestione";
import { Messaggio, Selezione } from "../componenti/moduli";
import { RUOLI, STATI, testoErrore } from "./testi";

interface Props {
  client: Client;
  tenantId: string;
  /** Nomi delle sedi note all'attore (profilo); le altre si mostrano come «altra sede». */
  nomiSedi: Record<string, string>;
  sessioneScaduta: () => void;
  fuso?: string | undefined;
  etichettaApri: (a: AccountPubblico) => string;
  suApri: (a: AccountPubblico) => void;
  /** Titolo accessibile della tabella. */
  didascalia: string;
}

export const sediDi = (a: AccountPubblico, nomi: Record<string, string>) =>
  a.site_ids.length === 0 ? "nessuna" : a.site_ids.map((s) => nomi[s] ?? "altra sede").join(", ");

export default function ElencoAccount({ client, tenantId, nomiSedi, sessioneScaduta, fuso, etichettaApri, suApri, didascalia }: Props) {
  const [stato, setStato] = useState<"" | StatoAccount>("");
  const [ricerca, setRicerca] = useState("");
  const [items, setItems] = useState<AccountPubblico[] | null>(null);
  const [prossimo, setProssimo] = useState<string | null>(null);
  const [agg, setAgg] = useState<string | undefined>();
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const generazione = useRef(0);

  const carica = useCallback(
    async (cursore?: string) => {
      const gen = ++generazione.current;
      setInvio(true);
      setErrore(undefined);
      const e = await elencoAccount(client, tenantId, { ...(stato ? { stato } : {}), ...(cursore ? { cursore } : {}) });
      if (gen !== generazione.current) return; // risposta di un filtro superato o dopo lo smontaggio
      setInvio(false);
      if (e.tipo === "non_autenticato") return sessioneScaduta();
      if (e.tipo !== "ok") return setErrore(testoErrore(e));
      setItems((prima) => (cursore && prima ? [...prima, ...e.dati.items] : e.dati.items));
      setProssimo(e.dati.next);
      setAgg(new Intl.DateTimeFormat("it-IT", { timeStyle: "short", ...(fuso ? { timeZone: fuso } : {}) }).format(new Date()));
    },
    [client, tenantId, stato, fuso, sessioneScaduta],
  );

  useEffect(() => {
    setItems(null);
    void carica();
    return () => { generazione.current += 1; };
  }, [carica]);

  const q = ricerca.trim().toLowerCase();
  const visibili = (items ?? []).filter((a) => !q || a.display_name.toLowerCase().includes(q) || a.username.toLowerCase().includes(q));

  return (
    <section aria-labelledby="titolo-elenco-account">
      <h2 id="titolo-elenco-account">Elenco degli account</h2>
      <div className="filtri">
        <Selezione
          id="filtro-stato"
          etichetta="Stato"
          valore={stato}
          suCambio={(v) => setStato(v as "" | StatoAccount)}
          vuota="Tutti gli stati"
          opzioni={(Object.keys(STATI) as StatoAccount[]).map((s) => ({ valore: s, testo: STATI[s]! }))}
        />
        <div className="campo">
          <label htmlFor="ricerca-account">Cerca per nome o nome utente</label>
          <input id="ricerca-account" type="search" autoComplete="off" value={ricerca} onChange={(e) => setRicerca(e.target.value)} aria-describedby="aiuto-ricerca" />
          <p id="aiuto-ricerca" className="aiuto">Filtra gli account già caricati nell'elenco.</p>
        </div>
      </div>
      <Messaggio testo={errore} />
      {errore && <button type="button" onClick={() => void carica()}>Riprova</button>}
      {items === null ? (
        !errore && <p role="status">Caricamento degli account…</p>
      ) : (
        <>
          {agg && <p className="aiuto">Elenco aggiornato alle {agg}.</p>}
          <table>
            <caption>{didascalia}</caption>
            <thead>
              <tr>
                <th scope="col">Nome</th>
                <th scope="col">Nome utente</th>
                <th scope="col">Ruolo</th>
                <th scope="col">Sedi</th>
                <th scope="col">Stato</th>
                <th scope="col">Azione</th>
              </tr>
            </thead>
            <tbody>
              {visibili.length === 0 && (
                <tr>
                  <td colSpan={6}>
                    {items.length === 0
                      ? stato
                        ? "Nessun account in questo stato."
                        : "Nessun account ancora. Creane uno con «Nuovo account»."
                      : "Nessun account corrisponde alla ricerca. Controlla il testo o carica altri account."}
                  </td>
                </tr>
              )}
              {visibili.map((a) => (
                <tr key={a.id}>
                  <td>{a.display_name}</td>
                  <td>{a.username}</td>
                  <td>{RUOLI[a.role_code]}</td>
                  <td>{sediDi(a, nomiSedi)}</td>
                  <td>{STATI[a.status]}</td>
                  <td><button type="button" onClick={() => suApri(a)}>{etichettaApri(a)}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {prossimo && (
            <button type="button" disabled={invio} onClick={() => void carica(prossimo)}>{invio ? "Caricamento…" : "Carica altri account"}</button>
          )}
        </>
      )}
    </section>
  );
}
