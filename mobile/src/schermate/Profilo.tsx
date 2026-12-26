import { useNetworkState } from "expo-network";
import { useState } from "react";
import { ScrollView, StyleSheet, Text } from "react-native";

import { useAdesso } from "../agenda/usoAgenda";
import { MSG_LAVORO_OFFLINE_NON_VALIDO, MSG_REVOCATO } from "../auth/porta-offline-pura";
import { testoTitolo } from "../auth/titolo-offline-pura";
import { useLavoro } from "../lavoro/uso";
import { useAzioniSessione, useStatoApp } from "../stato";
import { colori, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

/** Il telefono e l'account: stato della sessione e del lavoro offline, registrazioni ancora da inviare, sblocco e uscita. */
export function Profilo({ apriCoda }: { apriCoda: () => void }) {
  const stato = useStatoApp();
  const { gestore, biometriaDisponibile } = useAzioniSessione();
  const { lavoro, s } = useLavoro();
  const rete = useNetworkState();
  const [messaggio, setMessaggio] = useState("");
  useAdesso(); // la scadenza passa col tempo: si rilegge lo stato del titolo ogni 30 secondi

  if (stato.fase !== "pronta") return null; // Profilo esiste solo con la sessione pronta (App.tsx)
  const statoTitolo = gestore.titolo.stato;
  const daVerificare = s.daVerificare.length;

  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      {!stato.verificata && (
        <>
          <Text style={stili.avviso}>
            Avviso: sessione presente ma non verificata. Il server non è raggiungibile: le registrazioni restano salvate sul telefono.
          </Text>
          <Pulsante secondario titolo="Riprovare la verifica" onPress={() => void gestore.verifica()} />
        </>
      )}
      <Text style={stili.testo}>Database locale cifrato (SQLCipher {stato.versioneCifratura})</Text>
      <Text style={stili.testo}>{testoTitolo(gestore.titolo)}</Text>
      <Text style={stili.testo}>Rete: {rete.isInternetReachable ? "disponibile" : "assente o sconosciuta"}</Text>
      <Text style={stili.testo}>Registrazioni in attesa di invio: {s.inAttesa.length}</Text>
      {(daVerificare > 0 || gestore.dispositivoRevocato) && (
        <Text style={stili.avviso}>
          {daVerificare > 0 ? `Registrazioni da verificare: ${daVerificare}. ` : ""}
          {MSG_REVOCATO}
        </Text>
      )}
      {statoTitolo === "revocato" && daVerificare === 0 && !gestore.dispositivoRevocato && (
        <Text style={stili.avviso}>{MSG_LAVORO_OFFLINE_NON_VALIDO}</Text>
      )}
      {messaggio !== "" && (
        <Text style={stili.testo} accessibilityLiveRegion="polite">
          {messaggio}
        </Text>
      )}
      <Pulsante secondario titolo="Vedere le registrazioni" onPress={() => apriCoda()} />
      {biometriaDisponibile && (
        <Pulsante
          secondario
          titolo={stato.biometriaAttiva ? "Disattivare lo sblocco biometrico" : "Attivare lo sblocco biometrico"}
          onPress={async () => {
            if (stato.biometriaAttiva) await gestore.disattivaBiometria();
            else if (!(await gestore.attivaBiometria())) setMessaggio("Sblocco biometrico non attivato.");
          }}
        />
      )}
      <Pulsante
        secondario
        titolo="Uscire dall'account"
        onPress={async () => {
          setMessaggio("");
          await lavoro.giro(); // prima di uscire si prova a inviare ciò che resta
          const esito = await gestore.esci();
          if (!esito.ok) setMessaggio(esito.messaggio);
        }}
      />
    </ScrollView>
  );
}

const stili = StyleSheet.create({
  pagina: { gap: spazio.s + 4, padding: spazio.m },
  testo: { color: colori.testo, fontSize: testoBase },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
});
