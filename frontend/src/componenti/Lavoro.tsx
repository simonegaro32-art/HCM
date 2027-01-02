// Area di lavoro della sede attiva. Montata con key = id sede: al cambio sede tutto lo stato locale sparisce.
import { lazy, Suspense, useState } from "react";
import { useSede } from "../contesto/sede";
import type { Client } from "../api/client";
import type { Meta, Vai } from "../hub/contesto";

// Ogni pagina e un pezzo separato del bundle, scaricato solo quando serve.
const Eventi = lazy(() => import("../pagine/Eventi"));
const Parametri = lazy(() => import("../pagine/Parametri"));
const Quadro = lazy(() => import("../hub/Quadro"));
const Visite = lazy(() => import("../hub/Visite"));
const Cerca = lazy(() => import("../hub/Cerca"));
const StoricoSede = lazy(() => import("../hub/StoricoSede"));
const Esporta = lazy(() => import("../hub/Esporta"));
const Bozze = lazy(() => import("../hub/Bozze"));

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

type Pagina = "inizio" | "visite" | "cerca" | "storico" | "esporta" | "bozze" | "eventi" | "parametri";
const PAGINE: { id: Pagina; nome: string }[] = [
  { id: "inizio", nome: "Inizio" }, { id: "visite", nome: "Visite" }, { id: "cerca", nome: "Cerca" }, { id: "storico", nome: "Storico" },
  { id: "esporta", nome: "Esporta" }, { id: "bozze", nome: "Bozze" }, { id: "eventi", nome: "Eventi" }, { id: "parametri", nome: "Parametri" },
];

export default function Lavoro({ client, paginaIniziale, visitaIniziale, vai }: { client: Client; paginaIniziale?: "parametri" | undefined; /** Visita da aprire subito, arrivando da un'altra area. */ visitaIniziale?: string | undefined; /** Destinazioni fuori da quest'area. */ vai(m: Exclude<Meta, { t: "visita" }>): void }) {
  const [pagina, setPagina] = useState<Pagina>(visitaIniziale ? "visite" : (paginaIniziale ?? "inizio"));
  const [visita, setVisita] = useState<{ id: string; bozza?: string | undefined; n: number } | undefined>(visitaIniziale ? { id: visitaIniziale, n: 1 } : undefined);
  const [inInvio, setInInvio] = useState(false); // una conferma e in viaggio: cambiando pagina se ne perderebbe l'esito
  const apri = (p: Pagina) => { setVisita(undefined); setPagina(p); };
  const naviga: Vai = (m) => {
    if (m.t !== "visita") return vai(m);
    setVisita((x) => ({ id: m.id, bozza: m.bozza, n: (x?.n ?? 0) + 1 }));
    setPagina("visite");
  };
  return (
    <>
      <nav className="pagine" aria-label="Pagine della sede">
        {PAGINE.map((p) => <button key={p.id} type="button" aria-current={pagina === p.id ? "page" : undefined} disabled={inInvio} onClick={() => apri(p.id)}>{p.nome}</button>)}
      </nav>
      <Suspense fallback={<p>Caricamento pagina…</p>}>
        {pagina === "inizio" && <Quadro client={client} vai={naviga} />}
        {pagina === "visite" && <Visite key={visita?.n ?? 0} client={client} vai={naviga} iniziale={visita} suInvio={setInInvio} />}
        {pagina === "cerca" && <Cerca client={client} vai={naviga} />}
        {pagina === "storico" && <StoricoSede client={client} />}
        {pagina === "esporta" && <Esporta client={client} />}
        {pagina === "bozze" && <Bozze client={client} vai={naviga} />}
        {pagina === "eventi" && <Eventi client={client} />}
        {pagina === "parametri" && <Parametri client={client} />}
      </Suspense>
      {pagina === "inizio" && <Appunto />}
    </>
  );
}
