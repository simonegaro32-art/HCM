// Icone dell'hub, disegnate qui: nessuna libreria. Stanno sempre accanto a una parola, quindi il lettore di schermo le salta.
import type { ReactNode } from "react";

const DISEGNI = {
  agenda: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M3 10h18M8 3v4M16 3v4" /></>,
  persona: <><circle cx="12" cy="8" r="4" /><path d="M4 21c0-4 4-6 8-6s8 2 8 6" /></>,
  squadra: <><circle cx="9" cy="8" r="4" /><path d="M2 21c0-4 3-6 7-6s7 2 7 6M16 4a4 4 0 0 1 0 8M18 15c3 1 4 3 4 6" /></>,
  messaggi: <path d="M4 4h16v12H9l-5 4z" />,
  cerca: <><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></>,
  impostazioni: <><circle cx="12" cy="12" r="3" /><circle cx="12" cy="12" r="7" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2" /></>,
  avanti: <path d="m9 5 7 7-7 7" />,
} satisfies Record<string, ReactNode>;
export type NomeIcona = keyof typeof DISEGNI;

export default function Icona({ nome }: { nome: NomeIcona }) {
  return <svg className="icona" viewBox="0 0 24 24" aria-hidden="true" focusable="false">{DISEGNI[nome]}</svg>;
}
