import { randomUUID } from "expo-crypto";
import { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import {
  inviaSpunta,
  leggiChecklist,
  riepilogo,
  testoEsitoSpunta,
  testoStato,
  type ChecklistDelGiorno,
  type Spunta,
  type VoceMia,
} from "../checklist/checklist-pura";
import { URL_API } from "../config";
import { useAzioniSessione } from "../stato";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";

/**
 * Checklist di oggi (W-REQ-005, D18): una voce per attrezzatura, due pulsanti grandi «Ce l'ho» e «Manca». Una
 * mancanza va subito in sede (esiti dell'hub); nessuna visita cambia da sola. Serve la rete (M05): senza rete lo si
 * dice e nulla risulta inviato. Lo stesso tocco ripetuto dopo un errore di rete riusa lo stesso id di invio.
 */
export function Checklist() {
  const { gestore } = useAzioniSessione();
  const [dati, setDati] = useState<ChecklistDelGiorno | "carico" | { errore: string }>("carico");
  const [messaggio, setMessaggio] = useState("");
  const [invio, setInvio] = useState<string | null>(null);
  const tentativi = useRef(new Map<string, string>()); // voce+stato+revisione -> id dell'invio
  const fetch = useCallback((u: string, i?: RequestInit) => gestore.sessione.fetch(u, i), [gestore]);

  const carica = useCallback(async () => {
    const e = await leggiChecklist(fetch, URL_API);
    if (e.tipo === "ok") setDati(e.dati);
    else setDati({ errore: e.tipo === "rete" ? "Senza rete la checklist non si carica: riprova quando c'è connessione." : "Checklist non disponibile. Riprova più tardi." });
  }, [fetch]);
  useEffect(() => {
    void carica();
  }, [carica]);

  async function spunta(checklistId: string, voce: VoceMia, stato: Spunta) {
    if (invio !== null) return;
    setMessaggio("");
    const chiave = `${voce.item_id}:${stato}:${voce.revision}`;
    const id = tentativi.current.get(chiave) ?? randomUUID();
    tentativi.current.set(chiave, id);
    setInvio(voce.item_id);
    const e = await inviaSpunta(fetch, URL_API, checklistId, voce, stato, id);
    setInvio(null);
    if (e.tipo === "ok") {
      tentativi.current.delete(chiave);
      setMessaggio(e.mancanza ? `Segnalato in sede: manca ${e.voce.label}.` : `Fatto: ${e.voce.label} controllata.`);
      setDati((d) =>
        typeof d === "object" && "checklists" in d
          ? { ...d, checklists: d.checklists.map((c) => ({ ...c, items: c.items.map((v) => (v.item_id === e.voce.item_id ? e.voce : v)) })) }
          : d,
      );
      return;
    }
    setMessaggio(testoEsitoSpunta(e));
    if (e.tipo === "cambiata") await carica();
  }

  if (dati === "carico") return <Text style={stili.testo}>Caricamento della checklist…</Text>;
  if ("errore" in dati) {
    return (
      <View style={stili.pagina}>
        <Text style={stili.avviso}>{dati.errore}</Text>
        <Pulsante titolo="Riprovare" onPress={() => void carica()} />
      </View>
    );
  }
  return (
    <ScrollView contentContainerStyle={stili.pagina}>
      {messaggio !== "" && (
        <Text style={stili.testo} accessibilityLiveRegion="polite">
          {messaggio}
        </Text>
      )}
      {dati.checklists.length === 0 && <Text style={stili.testo}>Oggi non hai attrezzature da controllare.</Text>}
      {dati.checklists.map((c) => (
        <View key={c.checklist_id} style={stili.blocco}>
          <Text style={stili.titolo} accessibilityRole="header">
            Checklist di oggi · {c.site_name}
          </Text>
          <Text style={stili.testo}>{riepilogo(c.items)}</Text>
          {c.items.map((v) => (
            <View key={v.item_id} style={stili.voce}>
              <Text style={stili.nome}>{v.label}</Text>
              <Text style={v.status === "non_disponibile" ? stili.avviso : stili.testo}>Stato: {testoStato(v.status)}</Text>
              <View style={stili.azioni}>
                <Pulsante titolo={`Ce l'ho: ${v.label}`} etichetta="Ce l'ho" disattivo={invio !== null} onPress={() => void spunta(c.checklist_id, v, "disponibile")} />
                <Pulsante titolo={`Manca: ${v.label}`} etichetta="Manca" disattivo={invio !== null} onPress={() => void spunta(c.checklist_id, v, "non_disponibile")} />
              </View>
            </View>
          ))}
        </View>
      ))}
      <Pulsante titolo="Aggiornare la checklist" onPress={() => void carica()} />
    </ScrollView>
  );
}

function Pulsante(p: { titolo: string; etichetta?: string; disattivo?: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={p.titolo}
      accessibilityState={{ disabled: p.disattivo === true }}
      disabled={p.disattivo}
      onPress={p.onPress}
      style={({ pressed }) => [stili.pulsante, pressed && stili.premuto, p.disattivo === true && stili.disattivo]}
    >
      <Text style={stili.testoPulsante}>{p.etichetta ?? p.titolo}</Text>
    </Pressable>
  );
}

const stili = StyleSheet.create({
  pagina: { gap: spazio.m, padding: spazio.m },
  blocco: { gap: spazio.s },
  voce: { borderTopWidth: 1, borderColor: colori.bordo, paddingTop: spazio.s, gap: spazio.s },
  azioni: { flexDirection: "row", gap: spazio.s, flexWrap: "wrap" },
  titolo: { color: colori.testo, fontSize: testoBase + 2, fontWeight: "700" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  pulsante: { minHeight: bersaglioMinimo, minWidth: 120, justifyContent: "center", alignItems: "center", paddingHorizontal: spazio.m, borderRadius: raggio, backgroundColor: colori.accento },
  premuto: { opacity: 0.8 },
  disattivo: { opacity: 0.5 },
  testoPulsante: { color: colori.sulAccento, fontSize: testoBase, fontWeight: "700" },
});
