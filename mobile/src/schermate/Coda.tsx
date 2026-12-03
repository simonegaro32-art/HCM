import { useEffect, useState } from "react";
import { FlatList, StyleSheet, Text, View } from "react-native";

import { useStatoApp } from "../stato";
import type { Voce } from "../sync/coda";

export function Coda() {
  const stato = useStatoApp();
  const [voci, setVoci] = useState<Voce[]>([]);

  useEffect(() => {
    if (stato.fase !== "pronta") return;
    void Promise.all([stato.coda.pendenti(), stato.coda.conflitti()]).then(([p, c]) => setVoci([...p, ...c]));
  }, [stato]);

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
