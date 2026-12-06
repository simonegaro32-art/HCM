// Bozze solo in memoria (W-HUB-016): mai su disco, mai in localStorage. La chiave e (azienda, account, sede):
// la bozza di una sede non compare mai sotto un'altra. Si svuotano all'uscita e a ogni 401.
export interface ChiaveBozza {
  tenantId: string;
  accountId: string;
  siteId: string;
}

export interface ArchivioBozze {
  leggi(chiave: ChiaveBozza, nome: string): string;
  scrivi(chiave: ChiaveBozza, nome: string, valore: string): void;
  svuota(): void;
}

export function creaArchivioBozze(): ArchivioBozze {
  const m = new Map<string, string>();
  const k = (c: ChiaveBozza, nome: string) => JSON.stringify([c.tenantId, c.accountId, c.siteId, nome]);
  return {
    leggi: (c, nome) => m.get(k(c, nome)) ?? "",
    scrivi: (c, nome, valore) => void (valore ? m.set(k(c, nome), valore) : m.delete(k(c, nome))),
    svuota: () => m.clear(),
  };
}
