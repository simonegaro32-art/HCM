// Storico degli eventi di un elemento del catalogo, con i nomi precedenti (CA-CFG-007-01: label_before/label_after).
import type { EventoCatalogo } from "./api";
import { AZIONI, quando } from "./testi";

export default function Storico({ eventi, fuso, titolo }: { eventi: EventoCatalogo[]; fuso?: string; titolo: string }) {
  if (eventi.length === 0) return <p>Nessun evento registrato.</p>;
  const righe = [...eventi].sort((a, b) => b.created_at.localeCompare(a.created_at));
  return (
    <table>
      <caption>{titolo}</caption>
      <thead><tr><th scope="col">Quando</th><th scope="col">Che cosa</th><th scope="col">Nome prima</th><th scope="col">Nome dopo</th></tr></thead>
      <tbody>
        {righe.map((e, i) => (
          <tr key={`${e.created_at}-${i}`}>
            <td className="numeri">{quando(e.created_at, fuso)}</td>
            <td>{AZIONI[e.action]}</td>
            <td>{e.label_before ?? "—"}</td>
            <td>{e.label_after ?? "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
