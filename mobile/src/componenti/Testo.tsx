// Testo e campi con il carattere dell'app. Ogni schermata li prende da qui e non da react-native, così il carattere si decide
// una volta sola (src/tema.ts). Il testo ingrandito dal telefono resta attivo.
import { StyleSheet, Text as TestoNativo, TextInput as CampoNativo, type TextInputProps, type TextProps } from "react-native";

import { carattere } from "../tema";

export function Text({ style, ...altro }: TextProps) {
  return <TestoNativo {...altro} style={[stili.base, style]} />;
}
export function TextInput({ style, ...altro }: TextInputProps) {
  return <CampoNativo {...altro} style={[stili.base, style]} />;
}

const stili = StyleSheet.create({ base: { fontFamily: carattere } });
