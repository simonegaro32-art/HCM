// Le pagine della sede che non chiedono altro che la sede attiva. App le monta con una key per sede e pagina: cambiando,
// tutto lo stato locale sparisce.
import { lazy } from "react";
import type { Client } from "../api/client";
import type { Vai } from "../hub/contesto";
import type { Pagina } from "../menu/voci";
import Appunto from "./Appunto";

// Ogni pagina e un pezzo separato del bundle, scaricato solo quando serve.
const Eventi = lazy(() => import("../pagine/Eventi"));
const Parametri = lazy(() => import("../pagine/Parametri"));
const Quadro = lazy(() => import("../hub/Quadro"));
const Visite = lazy(() => import("../hub/Visite"));
const Cerca = lazy(() => import("../hub/Cerca"));
const StoricoSede = lazy(() => import("../hub/StoricoSede"));
const Esporta = lazy(() => import("../hub/Esporta"));
const Bozze = lazy(() => import("../hub/Bozze"));

export type PaginaLavoro = Extract<Pagina, "inizio" | "visite" | "cerca" | "storico" | "esporta" | "bozze" | "eventi" | "parametri">;

export default function Lavoro({ client, pagina, visita, vai, suInvio }: {
  client: Client;
  pagina: PaginaLavoro;
  /** Visita da aprire subito, con l'eventuale bozza. */
  visita?: { id: string; bozza?: string | undefined } | undefined;
  vai: Vai;
  /** Una conferma e in viaggio: cambiando pagina se ne perderebbe l'esito. */
  suInvio(attivo: boolean): void;
}) {
  switch (pagina) {
    case "inizio": return <><Quadro client={client} vai={vai} /><Appunto /></>;
    case "visite": return <Visite client={client} vai={vai} iniziale={visita} suInvio={suInvio} />;
    case "cerca": return <Cerca client={client} vai={vai} />;
    case "storico": return <StoricoSede client={client} />;
    case "esporta": return <Esporta client={client} />;
    case "bozze": return <Bozze client={client} vai={vai} />;
    case "eventi": return <Eventi client={client} />;
    case "parametri": return <Parametri client={client} />;
    default: return pagina satisfies never; // una pagina nuova senza il suo caso non si compila
  }
}
