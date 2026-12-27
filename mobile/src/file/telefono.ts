/**
 * Ciò che dei file tocca il telefono (W-CHT-003): fotocamera, raccolta, documenti e apertura. Nel telefono in chiaro un file ci sta solo
 * mentre lo si guarda: la copia che crea chi sceglie si toglie appena letta, quella aperta quando si torna all'app o la si chiude.
 */
import { Directory, File, Paths } from "expo-file-system";
import * as Foto from "expo-image-picker";

import { nomeFoto, nonAmmesso, TIPI_DOCUMENTO, tipoDi, type FileScelto } from "./file-pura";

export interface Scelti {
  readonly file: readonly FileScelto[];
  /** Codici di ciò che non si è potuto prendere. */
  readonly scartati: readonly string[];
}
const NESSUNO: Scelti = { file: [], scartati: [] };
/** Basta a leggere un foglio fotografato, e pesa circa un quarto (VALORE PROVVISORIO). */
const QUALITA = 0.6;

async function leggi(uri: string, nome: string | null, dichiarato: string | null | undefined): Promise<Scelti> {
  const f = new File(uri);
  try {
    const vero = nome ?? f.name;
    const tipo = tipoDi(vero, dichiarato ?? f.type);
    const no = nonAmmesso(tipo, f.size); // prima di caricarlo in memoria
    return no !== null || tipo === null ? { file: [], scartati: [no ?? "file_tipo_non_ammesso"] } : { file: [{ nome: vero, tipo, dati: await f.bytes() }], scartati: [] };
  } finally {
    // solo la copia fatta da chi sceglie: l'originale della persona non si tocca
    if (uri.startsWith(Paths.cache.uri)) f.delete();
  }
}
async function insieme(r: Foto.ImagePickerResult, nome: (a: Foto.ImagePickerAsset) => string | null): Promise<Scelti> {
  const tutti: Scelti[] = [];
  for (const a of r.assets ?? []) tutti.push(await leggi(a.uri, nome(a), a.mimeType));
  return { file: tutti.flatMap((x) => x.file), scartati: tutti.flatMap((x) => x.scartati) };
}

/** `null`: la persona non ha dato il permesso di usare la fotocamera. */
export async function scatta(adesso: number, fuso: string): Promise<Scelti | null> {
  if (!(await Foto.requestCameraPermissionsAsync()).granted) return null;
  return insieme(await Foto.launchCameraAsync({ mediaTypes: "images", quality: QUALITA, exif: false }), (a) => nomeFoto(adesso, fuso, a.mimeType ?? ""));
}
/** La raccolta si apre senza permessi: l'app vede solo le foto scelte. */
export async function scegliFoto(quante: number): Promise<Scelti> {
  return insieme(await Foto.launchImageLibraryAsync({ mediaTypes: "images", quality: QUALITA, exif: false, allowsMultipleSelection: quante > 1, selectionLimit: quante }), (a) => a.fileName ?? null);
}
export async function scegliDocumento(): Promise<Scelti> {
  const r = await File.pickFileAsync({ mimeTypes: TIPI_DOCUMENTO });
  return r.canceled ? NESSUNO : leggi(r.result.uri, null, r.result.type);
}

const DOCUMENTI = "documenti-aperti";
const FOTO = "foto-aperte";
function scrivi(cartella: string, nome: string, dati: Uint8Array): File {
  const d = new Directory(Paths.cache, cartella);
  d.create({ intermediates: true, idempotent: true });
  const f = new File(d, nome.replace(/[/\\:]/g, "_").replace(/^\.+/, "") || "file");
  f.create({ overwrite: true });
  f.writeSync(dati);
  return f;
}
function togli(cartella: string): void {
  const d = new Directory(Paths.cache, cartella);
  if (d.exists) d.delete();
}

/** `false`: sul telefono non c'è un'app che lo apre. */
export async function apriDocumento(nome: string, tipo: string, dati: Uint8Array): Promise<boolean> {
  const f = scrivi(DOCUMENTI, nome, dati);
  if (!(await f.canPreview({ mimeType: tipo }))) {
    chiudiDocumenti();
    return false;
  }
  await f.preview({ mimeType: tipo, title: nome });
  return true;
}
/** L'indirizzo da mostrare; poi `chiudiFoto`. */
export const apriFoto = (nome: string, dati: Uint8Array): string => scrivi(FOTO, nome, dati).uri;
export const chiudiFoto = (): void => togli(FOTO);
export const chiudiDocumenti = (): void => togli(DOCUMENTI);
/** All'avvio: ciò che è rimasto se l'app si è chiusa mentre si guardava o si sceglieva qualcosa. */
export const chiudiTutto = (): void => [DOCUMENTI, FOTO, "ImagePicker"].forEach(togli);
