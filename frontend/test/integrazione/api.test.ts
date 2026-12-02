// Client tipizzato contro l'API vera (prova compose, W-ARC-003): il backend decide i permessi.
import { expect, test } from "vitest";
import { creaClient, eventi, pronto } from "../../src/api/client";

const base = process.env.HCM_API_URL;

test.skipIf(!base)("API pronta e permessi verificati dal backend, non dalla UI", async () => {
  const client = creaClient(base!);
  expect(await pronto(client)).toBe(true);
  expect(await eventi(client, "sede", 0)).toEqual({ tipo: "negato", codice: 401 });
  expect(await eventi(client, "sede", 0, "ticket-inventato")).toEqual({ tipo: "negato", codice: 401 });
});
