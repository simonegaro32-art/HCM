// Sforamenti reali dell'operatore (W-STA-006, CA-STA-006-01, DEC-81). L'Amministrativo registra quando il lavoro è
// finito davvero: il tempo effettivo si salva com'è e il server confronta col turno in vigore (oltre il turno, con i
// minuti, o nessun turno quel giorno). Nessun turno o visita cambia. Più avanti lo segnalerà l'operatore dall'app.
// L'id dell'invio resta lo stesso finché l'invio non riesce: ripetere dopo un errore di rete non crea un doppione.
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { daOraLocale } from "../trasferimenti/ora";
import { leggiSforamenti, registraSforamento, type MotivoSforamento, type Problema, type Sforamento } from "./api";
import type { ContestoOperatori } from "./contesto";
import { TESTO_RETE } from "./testi";

export const MOTIVI_SFORAMENTO: { valore: MotivoSforamento; testo: string }[] = [
  { valore: "prestazione_prolungata", testo: "Prestazione più lunga del previsto" },
  { valore: "traffico", testo: "Traffico o viaggio più lungo" },
  { valore: "imprevisto", testo: "Imprevisto" },
  { valore: "altro", testo: "Altro" },
];
const testoMotivo = (m: string) => MOTIVI_SFORAMENTO.find((x) => x.valore === m)?.testo ?? "";

const PER_CODICE: Record<string, string> = {
  entro_il_turno: "a quell'ora l'operatore era ancora nel turno: non è uno sforamento.",
  prima_del_turno: "a quell'ora il turno non era ancora iniziato: non è uno sforamento.",
  fuori_dalla_sede: "a quell'ora l'operatore lavorava per un'altra sede (trasferimento): lo registra quella sede.",
  sforamento_non_valido: "l'ora di fine non è valida: non nel futuro, al più 72 ore fa e dentro il giorno del turno (fino al mattino dopo).",
  giorno_non_ammesso: "il giorno del turno va da oggi a 3 giorni fa.",
  evento_duplicato: "questo invio risulta già registrato con dati diversi. Ricarica la pagina e controlla l'elenco.",
  operatore_non_disponibile: "quel giorno l'operatore non lavorava per questa sede.",
};

function spiega(p: Problema, azione: string): string {
  const codice = p.campi.map((c) => c.codice).find((c) => PER_CODICE[c]) ?? p.code;
  const noto = PER_CODICE[codice];
  if (noto) return `Errore: ${noto}`;
  if (p.stato === 403) return "Il tuo accesso non consente questa operazione su questa sede.";
  return `Errore: ${azione} non è riuscita. Riprova.`;
}

const quando = (iso: string, fuso: string) => new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", timeZone: fuso }).format(new Date(iso));
const giornoIt = (iso: string) => iso.split("-").reverse().join("/");
const oggiSede = (fuso: string) => new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());

export default function Sforamenti({ ctx, operatoreId }: { ctx: ContestoOperatori; operatoreId: string }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [voci, setVoci] = useState<Sforamento[] | "carico" | { errore: string }>("carico");
  const [giorno, setGiorno] = useState(() => oggiSede(fuso));
  const [fine, setFine] = useState("");
  const [motivo, setMotivo] = useState<MotivoSforamento>("prestazione_prolungata");
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<{ testo: string; ok?: boolean }>();
  const invioId = useRef(crypto.randomUUID());
  const viva = useRef(true);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const carica = useCallback(async (segnale?: AbortSignal) => {
    const e = await leggiSforamenti(client, tenantId, siteId, operatoreId, segnale);
    if (!viva.current || segnale?.aborted) return;
    if (e.tipo === "ok") setVoci(e.dati.items);
    else setVoci({ errore: e.tipo === "rete" ? TESTO_RETE("La lettura degli sforamenti") : fallimento(e, "La lettura degli sforamenti") });
  }, [client, tenantId, siteId, operatoreId, fallimento]);
  useEffect(() => {
    const c = new AbortController();
    void carica(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [carica]);

  async function registra(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setEsito(undefined);
    if (!giorno) return setEsito({ testo: "Errore: scegli il giorno del turno." });
    const ora = daOraLocale(fine, fuso);
    if (ora.tipo === "errore") {
      return setEsito({ testo: ora.motivo === "inesistente" ? "Errore: l'ora scelta non esiste nel fuso della sede (cambio dell'ora legale). Scegli un'altra ora." : "Errore: indica giorno e ora in cui il lavoro è finito davvero." });
    }
    setInvio(true);
    const e = await registraSforamento(client, tenantId, siteId, operatoreId, { service_date: giorno, ended_at: ora.iso, reason: motivo, client_event_id: invioId.current });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      invioId.current = crypto.randomUUID(); // l'invio è registrato: il prossimo è un fatto nuovo
      setFine("");
      const d = e.dati;
      setEsito({
        ok: true,
        testo: d.conflict === "oltre_turno"
          ? `Fatto: sforamento registrato, ${d.overrun_minutes} minuti oltre la fine prevista delle ${quando(d.planned_end!, fuso)}.`
          : "Fatto: sforamento registrato. Attenzione: quel giorno l'operatore non aveva un turno in questa sede.",
      });
      await carica();
    } else {
      setEsito({ testo: e.tipo === "rete" ? TESTO_RETE("La registrazione dello sforamento") : fallimento(e, "La registrazione dello sforamento", spiega) });
    }
  }

  return (
    <section className="sezione" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Sforamenti del turno</h4>
      <form className="modulo" onSubmit={(ev) => void registra(ev)} aria-labelledby={`${uid}-f`}>
        <h5 id={`${uid}-f`}>Registra uno sforamento</h5>
        <p>Usalo quando l'operatore ha finito di lavorare dopo la fine del turno. L'ora resta quella reale e non si corregge dopo; il turno e le visite non cambiano.</p>
        <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
        <div className="campo">
          <label htmlFor={`${uid}-g`}>Giorno del turno</label>
          <input id={`${uid}-g`} type="date" value={giorno} aria-describedby={`${uid}-g-aiuto`} onChange={(ev) => setGiorno(ev.target.value)} />
          <p id={`${uid}-g-aiuto`} className="aiuto">Da oggi a 3 giorni fa. Per un turno della sera finito dopo mezzanotte scegli il giorno in cui è iniziato.</p>
        </div>
        <div className="campo">
          <label htmlFor={`${uid}-o`}>Ora reale di fine lavoro</label>
          <input id={`${uid}-o`} type="datetime-local" value={fine} aria-describedby={`${uid}-o-aiuto`} onChange={(ev) => setFine(ev.target.value)} />
          <p id={`${uid}-o-aiuto`} className="aiuto">Ora della sede. Mai nel futuro, al più 72 ore fa.</p>
        </div>
        <Selezione id={`${uid}-m`} etichetta="Motivo dello sforamento" valore={motivo} suCambio={(v) => setMotivo(v as MotivoSforamento)} opzioni={MOTIVI_SFORAMENTO} />
        <div className="azioni"><button type="submit" disabled={invio}>{invio ? "Invio in corso…" : "Registra sforamento"}</button></div>
      </form>
      {voci === "carico" ? (
        <p role="status">Caricamento degli sforamenti…</p>
      ) : "errore" in voci ? (
        <p role="alert">{voci.errore}</p>
      ) : voci.length === 0 ? (
        <p>Nessuno sforamento registrato in questa sede.</p>
      ) : (
        <table>
          <caption>Sforamenti registrati in questa sede, dal più recente. Orari nel fuso della sede.</caption>
          <thead><tr><th scope="col">Giorno</th><th scope="col">Fine reale</th><th scope="col">Fine prevista</th><th scope="col">Oltre il turno</th><th scope="col">Motivo</th><th scope="col">Registrato</th></tr></thead>
          <tbody>
            {voci.map((s) => (
              <tr key={s.id}>
                <th scope="row">{giornoIt(s.service_date)}</th>
                <td className="numeri">{quando(s.ended_at, fuso)}</td>
                <td className="numeri">{s.planned_end ? quando(s.planned_end, fuso) : "Nessun turno"}</td>
                <td className="numeri">{s.conflict === "oltre_turno" ? `${s.overrun_minutes} min` : "Senza turno"}</td>
                <td>{testoMotivo(s.reason)}</td>
                <td className="numeri">{quando(s.reported_at, fuso)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
