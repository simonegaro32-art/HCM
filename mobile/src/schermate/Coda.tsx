import { useState } from "react";
import { ScrollView, StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { useAdesso } from "../agenda/usoAgenda";
import { MSG_REVOCATO, puoMostrareContenuto } from "../auth/porta-offline-pura";
import { TESTO_PROBLEMA } from "../file/file-pura";
import { useLavoro } from "../lavoro/uso";
import { useAzioniSessione } from "../stato";
import { colori, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { descrivi, Respinta } from "./Lavoro";

/** Le registrazioni ancora sul telefono. Partono da sole: qui si vedono, si può provare subito e si leggono quelle non accettate. */
export function Coda() {
  const { gestore } = useAzioniSessione();
  const { lavoro, s } = useLavoro();
  useAdesso(); // V5 si rivaluta col tempo: la scadenza passa anche senza altri eventi
  const [invio, setInvio] = useState(false);
  // V5: con il lavoro offline non valido restano i conteggi e i motivi; nomi di pazienti e attrezzature non si mostrano.
  const conNomi = puoMostrareContenuto(gestore.vistaPorta());
  const vuota = s.inAttesa.length + s.daControllare.length + s.daVerificare.length === 0;

  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      {vuota && <Text style={stili.testo}>La sede ha ricevuto tutto: sul telefono non resta niente da inviare.</Text>}
      {s.daControllare.length > 0 && (
        <View style={stili.gruppo}>
          <Text style={stili.titolo} accessibilityRole="header">
            Non accettate dalla sede: {s.daControllare.length}
          </Text>
          {s.daControllare.map((v) => (
            <Respinta key={v.id} voce={v} conNomi={conNomi} />
          ))}
        </View>
      )}
      {s.inAttesa.length > 0 && (
        <View style={stili.gruppo}>
          <Text style={stili.titolo} accessibilityRole="header">
            In attesa di invio: {s.inAttesa.length}
          </Text>
          <Text style={stili.testo}>
            {gestore.titolo.stato === "non_disponibile"
              ? "Questo telefono non può più inviare: chiama la sede."
              : s.invioFallito
                ? "La sede ha un problema tecnico. Le registrazioni sono al sicuro sul telefono e ripartono da sole."
                : s.problemaFile !== null
                  ? `Un file non parte: ${TESTO_PROBLEMA[s.problemaFile]} Le altre registrazioni partono appena c'è rete.`
                  : "Partono da sole appena c'è rete."}
          </Text>
          {s.inAttesa.map((v) => (
            <Text key={v.id} style={stili.voce}>
              {descrivi(s, v, lavoro.fuso(), conNomi)}
            </Text>
          ))}
          <Pulsante
            secondario
            titolo={invio ? "Invio in corso…" : "Provare adesso"}
            disabilitato={invio}
            onPress={() => {
              setInvio(true);
              void lavoro.giro(true).finally(() => setInvio(false));
            }}
          />
        </View>
      )}
      {s.daVerificare.length > 0 && (
        <View style={stili.gruppo}>
          <Text style={stili.titolo} accessibilityRole="header">
            Da verificare: {s.daVerificare.length}
          </Text>
          <Text style={stili.testo}>{MSG_REVOCATO}</Text>
        </View>
      )}
    </ScrollView>
  );
}

const stili = StyleSheet.create({
  pagina: { flexGrow: 1, gap: spazio.l, padding: spazio.m, backgroundColor: colori.sfondo },
  gruppo: { gap: spazio.s },
  titolo: { color: colori.testo, fontSize: 18, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  voce: { color: colori.testo, fontSize: testoBase, borderTopWidth: 1, borderColor: colori.bordo, paddingVertical: spazio.s },
});
