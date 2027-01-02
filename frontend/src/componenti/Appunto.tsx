import { useState } from "react";
import { useSede } from "../contesto/sede";

export default function Appunto() {
  const ctx = useSede();
  const [testo, setTesto] = useState(() => ctx.leggiBozza("appunto"));
  return (
    <section aria-labelledby="titolo-appunto">
      <h2 id="titolo-appunto">Appunto provvisorio</h2>
      <p>Resta solo in questa scheda e solo per la sede {ctx.sede.name}: non viene salvato sul server.</p>
      <label htmlFor="appunto">Appunto non salvato</label>
      <textarea id="appunto" rows={4} value={testo} onChange={(e) => { setTesto(e.target.value); ctx.scriviBozza("appunto", e.target.value); }} />
    </section>
  );
}
