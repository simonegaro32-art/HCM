import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";

import { Text, TextInput } from "../componenti/Testo";
import { useAzioniSessione, useStatoApp } from "../stato";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";

/** Avvio, sblocco o errore del database: nessun dato di lavoro finché la sessione non è pronta. */
export function Attesa() {
  const stato = useStatoApp();
  const testo =
    stato.fase === "errore"
      ? `Errore: database locale non disponibile. ${stato.messaggio}`
      : stato.fase === "sblocco"
        ? "Sblocco in corso. Se non riesci, potrai accedere di nuovo."
        : "Apertura dell'app in corso.";
  return (
    <View style={stili.pagina}>
      <Text style={stato.fase === "errore" ? stili.errore : stili.testo}>{testo}</Text>
    </View>
  );
}

export function Accesso() {
  const stato = useStatoApp();
  const { gestore } = useAzioniSessione();
  const [azienda, setAzienda] = useState("");
  const [utente, setUtente] = useState("");
  const [password, setPassword] = useState("");
  const [codice, setCodice] = useState("");

  if (stato.fase !== "accesso") return null;
  const occupato = stato.inCorso;

  return (
    <ScrollView contentContainerStyle={stili.pagina} keyboardShouldPersistTaps="handled">
      <Text accessibilityRole="header" style={stili.titolo}>
        Accesso
      </Text>
      {stato.avviso !== null && <Text style={stili.avviso}>Avviso: {stato.avviso}</Text>}
      {stato.errore !== null && (
        <Text accessibilityLiveRegion="polite" style={stili.errore}>
          Errore: {stato.errore}
        </Text>
      )}

      {stato.passo === "credenziali" && (
        <View style={stili.gruppo}>
          <Campo etichetta="Codice azienda" valore={azienda} cambia={setAzienda} />
          <Campo etichetta="Nome utente" valore={utente} cambia={setUtente} />
          <Campo etichetta="Password" valore={password} cambia={setPassword} segreto />
          <Pulsante
            titolo={occupato ? "Accesso in corso" : "Accedere"}
            disabilitato={occupato}
            onPress={() => void gestore.accedi(azienda, utente, password)}
          />
        </View>
      )}

      {stato.passo === "totp" && (
        <View style={stili.gruppo}>
          <Text style={stili.testo}>Inserisci il codice a 6 cifre dell'app di autenticazione.</Text>
          <Campo etichetta="Codice di verifica" valore={codice} cambia={setCodice} numerico />
          <Pulsante
            titolo={occupato ? "Verifica in corso" : "Verificare il codice"}
            disabilitato={occupato}
            onPress={() => {
              void gestore.inviaTotp(codice).finally(() => setCodice(""));
            }}
          />
          <Pulsante titolo="Ricominciare l'accesso" secondario onPress={() => gestore.ricomincia()} />
        </View>
      )}

      {stato.passo === "cambio_password" && (
        <View style={stili.gruppo}>
          <Pulsante titolo="Tornare all'accesso" secondario onPress={() => gestore.ricomincia()} />
        </View>
      )}
    </ScrollView>
  );
}

function Campo(p: { etichetta: string; valore: string; cambia: (v: string) => void; segreto?: boolean; numerico?: boolean }) {
  return (
    <View>
      <Text style={stili.etichetta}>{p.etichetta}</Text>
      <TextInput
        accessibilityLabel={p.etichetta}
        style={stili.campo}
        value={p.valore}
        onChangeText={p.cambia}
        autoCapitalize="none"
        autoCorrect={false}
        secureTextEntry={p.segreto === true}
        keyboardType={p.numerico === true ? "number-pad" : "default"}
        textContentType={p.segreto === true ? "password" : "none"}
      />
    </View>
  );
}

export function Pulsante(p: { titolo: string; onPress: () => void; disabilitato?: boolean; secondario?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: p.disabilitato === true }}
      disabled={p.disabilitato === true}
      onPress={p.onPress}
      style={[stili.pulsante, p.secondario === true && stili.pulsanteSecondario, p.disabilitato === true && stili.disabilitato]}
    >
      <Text style={[stili.testoPulsante, p.secondario === true && stili.testoSecondario]}>{p.titolo}</Text>
    </Pressable>
  );
}

const stili = StyleSheet.create({
  pagina: { backgroundColor: colori.sfondo, flexGrow: 1, gap: spazio.m, padding: spazio.m },
  gruppo: { gap: spazio.m },
  titolo: { color: colori.testo, fontSize: 24, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  etichetta: { color: colori.testo, fontSize: testoBase, fontWeight: "700", marginBottom: spazio.s },
  campo: {
    borderColor: colori.bordo,
    borderRadius: raggio,
    borderWidth: 1,
    color: colori.testo,
    fontSize: testoBase,
    minHeight: bersaglioMinimo,
    paddingHorizontal: spazio.m,
  },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
  pulsante: {
    alignItems: "center",
    backgroundColor: colori.accento,
    borderColor: colori.accento,
    borderRadius: raggio,
    borderWidth: 1,
    justifyContent: "center",
    minHeight: bersaglioMinimo,
    paddingHorizontal: spazio.m,
  },
  pulsanteSecondario: { backgroundColor: colori.sfondo },
  disabilitato: { opacity: 0.6 },
  testoPulsante: { color: colori.sulAccento, fontSize: testoBase, fontWeight: "700" },
  testoSecondario: { color: colori.accento },
});
