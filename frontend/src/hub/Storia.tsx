// Linea del tempo di eventi (UI-VIS-09, UI-VIS-10): che cosa, chi, quando, perche, prima e dopo. Sola lettura.
import { quandoSede } from "../trasferimenti/ora";
import type { Evento } from "./api";
import { testoCampo, testoEvento, testoMotivo, testoValore } from "./testi";

export function PrimaDopo({ e, nomi, fuso }: { e: Evento; nomi: Record<string, string>; fuso: string }) {
  const prima = e.before_after_minimal.before ?? {};
  const dopo = e.before_after_minimal.after ?? {};
  const campi = [...new Set([...Object.keys(prima), ...Object.keys(dopo)])].sort((a, b) => a.localeCompare(b));
  if (campi.length === 0) return <>Nessun dettaglio registrato</>;
  const v = (c: string, x: string | undefined) => (x === undefined ? undefined : testoValore(c, x, nomi, fuso));
  return (
    <ul>
      {campi.map((c) => {
        const [a, b] = [v(c, prima[c]), v(c, dopo[c])];
        return <li key={c}>{testoCampo(c)}: {a !== undefined && b !== undefined ? <>prima {a}, dopo <strong>{b}</strong></> : a !== undefined ? `prima ${a}` : b}</li>;
      })}
    </ul>
  );
}

export default function Storia({ eventi, nomi, fuso, didascalia, soggetto = false }: { eventi: Evento[]; nomi: Record<string, string>; fuso: string; didascalia: string; /** Mostra anche a che cosa si riferisce (storico della sede). */ soggetto?: boolean }) {
  return (
    <table>
      <caption>{didascalia}</caption>
      <thead><tr><th scope="col">Quando</th><th scope="col">Che cosa</th>{soggetto && <th scope="col">Riguarda</th>}<th scope="col">Prima e dopo</th><th scope="col">Motivo</th><th scope="col">Autore</th></tr></thead>
      <tbody>
        {eventi.map((e) => (
          <tr key={e.id}>
            <td className="numeri">{quandoSede(e.occurred_at, fuso)}</td>
            <th scope="row">{testoEvento(e)}</th>
            {soggetto && <td>{nomi[e.aggregate_id] ?? "Non visibile con il tuo accesso"}</td>}
            <td><PrimaDopo e={e} nomi={nomi} fuso={fuso} /></td>
            <td>{e.reason_code ? testoMotivo(e.reason_code) : "Nessuno"}</td>
            <td>{nomi[e.actor_account_id] ?? "Account non più visibile"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
