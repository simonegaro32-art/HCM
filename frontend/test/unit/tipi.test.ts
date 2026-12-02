// I tipi committati coincidono con quelli generati ora dal contratto OpenAPI (CA-ARC-003-01).
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import openapiTS, { astToString } from "openapi-typescript";
import { expect, test } from "vitest";

const repo = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
const radice = (p: string) => join(repo, p);

test("tipi API allineati al contratto backend/openapi.json", async () => {
  const contratto = JSON.parse(readFileSync(radice("backend/openapi.json"), "utf8"));
  const generati = astToString(await openapiTS(contratto));
  const committati = readFileSync(radice("packages/api-types/schema.d.ts"), "utf8");
  const corpo = (s: string) => s.slice(s.indexOf("export"));
  expect(corpo(committati).trim()).toBe(corpo(generati).trim());
});
