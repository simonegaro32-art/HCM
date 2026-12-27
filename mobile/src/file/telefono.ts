/**
 * Ciò che dei file tocca il telefono (W-CHT-003): fotocamera, raccolta, documenti e apertura. Nel telefono in chiaro un file ci sta solo
 * mentre lo si guarda: la copia che crea chi sceglie si toglie appena letta, quella aperta quando si torna all'app o la si chiude.
 */
import { Directory, File, Paths } from "expo-file-system";
import * as Foto from "expo-image-picker";

import { nomePer, nonAmmesso, TIPI_DOCUMENTO, tipoVero, type FileScelto } from "./file-pura";

export interface Scelti {
  readonly file: readonly FileScelto[];
  /** Codici di ciò che non si è potuto prendere. */
  readonly scartati: readonly string[];
}
/** Per dare un nome a ciò che non ne ha uno leggibile. */
export interface Quando { readonly adesso: number; readonly fuso: string }
const NESSUNO: Scelti = { file: [], scartati: [] };
/** Basta a leggere un foglio fotografato, e pesa circa un quarto (VALORE PROVVISORIO). */
const QUALITA = 0.6;

async function leggi(uri: string, nome: string, dichiarato: string | null | undefined, q: Quando): Promise<Scelti> {
  const no = (codice: string): Scelti => ({ file: [], scartati: [codice] });
  const f = new File(uri);
  try {
    const peso = nonAmmesso("", f.size); // prima di caricarlo in memoria
    if (peso !== null) return no(peso);
    const dati = await f.bytes();
    const tipo = tipoVero(nome, dichiarato ?? f.type, dati);
    return tipo === null ? no("file_tipo_non_ammesso") : { file: [{ nome: nomePer(nome, tipo, q.adesso, q.fuso), tipo, dati }], scartati: [] };
  } finally {
    // solo la copia fatta da chi sceglie: l'originale della persona non si tocca
    if (uri.startsWith(Paths.cache.uri) && f.exists) f.delete();
  }
}
async function insieme(r: Foto.ImagePickerResult, nome: (a: Foto.ImagePickerAsset) => string, q: Quando): Promise<Scelti> {
  const tutti: Scelti[] = [];
  for (const a of r.assets ?? []) tutti.push(await leggi(a.uri, nome(a), a.mimeType, q));
  return { file: tutti.flatMap((x) => x.file), scartati: tutti.flatMap((x) => x.scartati) };
}

/** `null`: la persona non ha dato il permesso di usare la fotocamera. */
export async function scatta(q: Quando): Promise<Scelti | null> {
  if (!(await Foto.requestCameraPermissionsAsync()).granted) return null;
  return insieme(await Foto.launchCameraAsync({ mediaTypes: "images", quality: QUALITA, exif: false }), () => "", q);
}
/** La raccolta si apre senza permessi: l'app vede solo le foto scelte. */
export async function scegliFoto(quante: number, q: Quando): Promise<Scelti> {
  return insieme(await Foto.launchImageLibraryAsync({ mediaTypes: "images", quality: QUALITA, exif: false, allowsMultipleSelection: quante > 1, selectionLimit: quante }), (a) => a.fileName ?? "", q);
}
export async function scegliDocumento(q: Quando): Promise<Scelti> {
  const r = await File.pickFileAsync({ mimeTypes: TIPI_DOCUMENTO });
  // il nome che dà l'altra app si avrebbe solo copiando il documento con quel nome, che può contenere un percorso: non si usa
  return r.canceled ? NESSUNO : leggi(r.result.uri, r.result.name, r.result.type, q);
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
