// Area di lavoro della sede attiva. Montata con key = id sede: al cambio sede tutto lo stato locale sparisce.
import { lazy, Suspense, useState } from "react";
import { useSede } from "../contesto/sede";
import type { Client } from "../api/client";

// Ogni pagina e un pezzo separato del bundle, scaricato solo quando serve.
const Eventi = lazy(() => import("../pagine/Eventi"));
const Parametri = lazy(() => import("../pagine/Parametri"));

function Appunto() {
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

export default function Lavoro({ client, paginaIniziale }: { client: Client; paginaIniziale?: "parametri" | undefined }) {
  const [pagina, setPagina] = useState<"appunto" | "eventi" | "parametri">(paginaIniziale ?? "appunto");
  const voce = (id: typeof pagina, nome: string) => (
    <button type="button" aria-current={pagina === id ? "page" : undefined} onClick={() => setPagina(id)}>{nome}</button>
  );
  return (
    <>
      <nav className="pagine" aria-label="Pagine della sede">
        {voce("appunto", "Appunto")}
        {voce("eventi", "Eventi")}
        {voce("parametri", "Parametri")}
      </nav>
      {pagina === "appunto" && <Appunto />}
      {pagina === "eventi" && (
        <Suspense fallback={<p>Caricamento pagina…</p>}>
          <Eventi client={client} />
        </Suspense>
      )}
      {pagina === "parametri" && (
        <Suspense fallback={<p>Caricamento pagina…</p>}>
          <Parametri client={client} />
        </Suspense>
      )}
    </>
  );
}
