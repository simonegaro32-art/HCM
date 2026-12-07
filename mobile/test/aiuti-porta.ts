import type { VistaPorta } from "../src/auth/porta-offline-pura";
import type { TitoloLocale } from "../src/auth/titolo-offline-pura";
import { valutaTitolo } from "../src/auth/titolo-offline-pura";
import type { Porta } from "../src/sync/coda";
import { ArchivioOperazioneMemoria, type ArchivioOperazione } from "../src/sync/operazione-aperta";
import { oraStimata } from "../src/auth/titolo-offline-pura";

export const T0 = Date.parse("2026-12-07T10:00:00Z");

export function titolo(parziale: Partial<TitoloLocale> = {}): TitoloLocale {
  return {
    versione: 1,
    grants: [{ id: "g-1", siteId: "s-1", expiresAt: T0 + 24 * 3_600_000 }],
    expiresAt: T0 + 24 * 3_600_000,
    serverTime: T0,
    ricevutoSistema: T0,
    ricevutoMonotono: 0,
    revocato: false,
    scartati: [],
    ...parziale,
  };
}

/** Porta di prova con orologio controllabile (sistema e monotono avanzano insieme). */
export function portaDiProva(opzioni: { titolo?: TitoloLocale | null; handshake?: boolean; operazioni?: ArchivioOperazione } = {}) {
  const stato = {
    titolo: opzioni.titolo === undefined ? titolo() : opzioni.titolo,
    nonDisponibile: false,
    handshake: opzioni.handshake ?? true,
    sistema: T0,
    monotono: 0,
  };
  const istanti = () => ({ sistema: stato.sistema, monotono: stato.monotono });
  const avanza = (ms: number) => {
    stato.sistema += ms;
    stato.monotono += ms;
  };
  const porta: Porta = {
    vista: (): VistaPorta => ({
      stato: stato.nonDisponibile ? "non_disponibile" : valutaTitolo(stato.titolo, istanti()).stato,
      titolo: stato.nonDisponibile ? null : stato.titolo,
    }),
    istanti,
    oraServerStimata: () => (stato.titolo === null ? null : oraStimata(stato.titolo, istanti())),
    grantId: () => stato.titolo?.grants[0]?.id ?? null,
    handshakeRiuscito: () => stato.handshake,
    operazioni: opzioni.operazioni ?? new ArchivioOperazioneMemoria(),
  };
  return { porta, stato, avanza };
}

export const portaAperta = (): Porta => portaDiProva().porta;
