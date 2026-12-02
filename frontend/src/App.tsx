import { lazy, Suspense, useMemo, useState } from "react";
import { creaClient, type Client } from "./api/client";

// Ogni pagina è un pezzo separato del bundle, scaricato solo quando serve.
const Eventi = lazy(() => import("./pagine/Eventi"));

export default function App({ client: dato }: { client?: Client }) {
  const client = useMemo(() => dato ?? creaClient(window.location.origin), [dato]);
  const [pagina, setPagina] = useState<"home" | "eventi">("home");
  return (
    <main>
      <h1>HCM Hub</h1>
      <nav>
        <button type="button" onClick={() => setPagina("eventi")}>
          Eventi
        </button>
      </nav>
      {pagina === "eventi" && (
        <Suspense fallback={<p>Caricamento pagina…</p>}>
          <Eventi client={client} />
        </Suspense>
      )}
    </main>
  );
}
