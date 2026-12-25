// Che cosa comporta una proposta urgente (W-URG-001, UI-REQ-06): da dove arriva la squadra, se e gia in giro e quali visite
// gia confermate cominciano piu tardi. Per le proposte normali non mostra nulla.
import type { Proposta } from "./pianApi";
import { testoImpatto } from "./pianModello";
import { DA_DOVE, GIRO_PARTITO } from "./pianTesti";

export default function Urgenza({ proposta: p, fuso }: { proposta: Proposta; fuso: string }) {
  if (!p.search_level) return null;
  const impatti = p.urgent_impacts ?? [];
  return (
    <>
      <p>{DA_DOVE[p.search_level]}. {impatti.length === 0 ? "Nessuna visita già confermata cambia orario." : ""}</p>
      {impatti.length > 0 && <ul>{impatti.map((i) => <li key={i.visit_id}><strong>Ritardo:</strong> {testoImpatto(i, fuso)}.</li>)}</ul>}
      {p.route_in_progress && <p className="messaggio attenzione">Attenzione: {GIRO_PARTITO}</p>}
    </>
  );
}
