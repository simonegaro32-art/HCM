import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// REQ-APP-011 / DEC-19: nessun GPS continuo dallo smartphone. Niente librerie, permessi o API di posizione.
const radice = path.resolve(__dirname, "..");

function sorgenti(cartella: string): string[] {
  return readdirSync(cartella).flatMap((nome) => {
    const p = path.join(cartella, nome);
    return statSync(p).isDirectory() ? sorgenti(p) : /\.tsx?$/.test(nome) ? [p] : [];
  });
}

describe("nessuna posizione sul dispositivo", () => {
  it("package.json non ha librerie di posizione", () => {
    const pkg = JSON.parse(readFileSync(path.join(radice, "package.json"), "utf8")) as Record<string, Record<string, string>>;
    const nomi = Object.keys({ ...pkg["dependencies"], ...pkg["devDependencies"] });
    expect(nomi.filter((n) => /location|geolocation|geofenc|background-fetch|task-manager/i.test(n))).toEqual([]);
  });

  it("app.json blocca i permessi di posizione", () => {
    const app = JSON.parse(readFileSync(path.join(radice, "app.json"), "utf8")) as { expo: { android: { blockedPermissions: string[] } } };
    for (const permesso of ["ACCESS_FINE_LOCATION", "ACCESS_COARSE_LOCATION", "ACCESS_BACKGROUND_LOCATION"]) {
      expect(app.expo.android.blockedPermissions).toContain(`android.permission.${permesso}`);
    }
  });

  it("src e App.tsx non usano API di posizione", () => {
    const file = [...sorgenti(path.join(radice, "src")), path.join(radice, "App.tsx")];
    const vietate = /expo-location|navigator\.geolocation|geolocation|watchPositionAsync|getCurrentPositionAsync|requestForegroundPermissions|requestBackgroundPermissions/;
    expect(file.filter((f) => vietate.test(readFileSync(f, "utf8")))).toEqual([]);
  });
});
