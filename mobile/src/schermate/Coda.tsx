import { useEffect, useState } from "react";
import { FlatList, StyleSheet, Text, View } from "react-native";

import { puoMostrareContenuto } from "../auth/porta-offline-pura";
import { useAzioniSessione, useStatoApp } from "../stato";
import type { Voce } from "../sync/coda";

export function Coda() {
  const stato = useStatoApp();
  const { gestore } = useAzioniSessione();
  const [voci, setVoci] = useState<Voce[]>([]);
  // V5 si rivaluta col tempo: la scadenza passa anche senza altri eventi (stesso intervallo della Home).
  const [, setTic] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setTic((n) => n + 1), 30_000);
    return () => clearInterval(id);
  }, []);
  const mostra = puoMostrareContenuto(gestore.vistaPorta());

  useEffect(() => {
    if (stato.fase !== "pronta") return;
    void Promise.all([stato.coda.pendenti(), stato.coda.conflitti(), stato.coda.daVerificare()]).then(([p, c, d]) =>
      setVoci([...p, ...c, ...d]),
    );
  }, [stato]);

  // V5: con il lavoro offline non valido restano solo i conteggi; il contenuto non si mostra.
  if (!mostra) {
    const attesa = voci.filter((v) => v.stato === "in_attesa").length;
    const conflitti = voci.length - attesa;
    return (
      <View style={stili.riga}>
        <Text>Operazioni in attesa di invio: {attesa}</Text>
        <Text>Operazioni da verificare: {conflitti}</Text>
        <Text>Il contenuto si vede solo con il lavoro offline valido: collegati a internet.</Text>
      </View>
    );
  }

  return (
    <FlatList
      data={voci}
      keyExtractor={(v) => v.id}
      ListEmptyComponent={<Text style={stili.riga}>Nessuna operazione in coda.</Text>}
      renderItem={({ item }) => (
        <View style={stili.riga}>
          <Text>{item.tipo} · {item.stato} · tentativi {item.tentativi}</Text>
          {item.motivo !== null && <Text>{item.motivo}</Text>}
        </View>
      )}
    />
  );
}

const stili = StyleSheet.create({
  riga: { padding: 12, borderBottomWidth: StyleSheet.hairlineWidth },
});
