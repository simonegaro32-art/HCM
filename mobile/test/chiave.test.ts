import { describe, expect, it } from "vitest";

import { chiaveValida, inEsadecimale, pragmaChiave } from "../src/db/chiave-pura";

describe("chiave del DB cifrato", () => {
  it("converte 32 byte in 64 caratteri esadecimali", () => {
    const byte = Uint8Array.from({ length: 32 }, (_, i) => i * 7);
    const hex = inEsadecimale(byte);
    expect(hex).toHaveLength(64);
    expect(hex.startsWith("00070e15")).toBe(true);
    expect(chiaveValida(hex)).toBe(true);
  });

  it("produce il PRAGMA a chiave grezza", () => {
    const hex = "ab".repeat(32);
    expect(pragmaChiave(hex)).toBe(`PRAGMA key = "x'${hex}'";`);
  });

  it.each(["", "ab".repeat(31), "AB".repeat(32), `${"ab".repeat(31)}zz`, `${"ab".repeat(32)}'; DROP TABLE coda_sync; --`])(
    "rifiuta chiavi non valide: %j",
    (chiave) => {
      expect(chiaveValida(chiave)).toBe(false);
      expect(() => pragmaChiave(chiave)).toThrow("non valida");
    },
  );
});
