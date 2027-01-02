import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { testoRespinta } from "../agenda/agenda-pura";
import { oggiIn } from "../agenda/date-pura";
import { useAdesso } from "../agenda/usoAgenda";
import { testoNegato } from "../auth/porta-offline-pura";
import { riepilogo, testoStato, type Spunta, type VoceMia } from "../checklist/checklist-pura";
import { esitoVoce, proiettaChecklist } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { AzioneNegata } from "../sync/coda";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";

/**
 * Checklist di oggi (W-REQ-005, D18): una voce per attrezzatura, due pulsanti grandi «Ce l'ho» e «Manca». Funziona anche senza rete
 * (DEC-151): la spunta si salva sul telefono e parte da sola. Che la sede sappia di una mancanza si dice solo quando l'ha
 * ricevuta; nessuna visita cambia da sola.
 */
export function Checklist() {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const [ultima, setUltima] = useState<{ id: string; nome: string; stato: Spunta } | null>(null);
  const [errore, setErrore] = useState("");
  const [salvo, setSalvo] = useState(false);

  async function spunta(checklistId: string, voce: VoceMia, stato: Spunta) {
    if (salvo) return;
    setSalvo(true);
    setErrore("");
    setUltima(null);
    try {
      setUltima({ id: await lavoro.spunta(checklistId, voce, stato), nome: voce.label, stato });
      void lavoro.invia();
    } catch (e) {
      setErrore(e instanceof AzioneNegata ? testoNegato(e.motivo) : "Non riesco a salvare la spunta sul telefono. Riprova.");
    }
    setSalvo(false);
  }

  const letta = s.checklist;
  if (letta === null || lavoro.visibilita() !== "tutto" || letta.dati.service_date !== oggiIn(lavoro.fuso(), lavoro.adesso())) {
    return (
      <View style={stili.pagina}>
        <Text style={s.problemaChecklist === null ? stili.testo : stili.avviso}>
          {s.problemaChecklist === null ? "Caricamento della checklist…" : s.problemaChecklist === "rete" ? "La checklist di oggi si carica con la rete: riprova quando c'è connessione." : s.problemaChecklist === "negato" ? "Non hai più accesso alla checklist. Chiama la sede." : "Checklist non disponibile. Riprova più tardi."}
        </Text>
        {s.problemaChecklist !== null && <Pulsante titolo="Riprovare" onPress={() => void lavoro.giro()} />}
      </View>
    );
  }
  const dati = proiettaChecklist(s, letta);
  const come = ultima === null ? null : esitoVoce(s, ultima.id);
  const messaggio =
    errore !== "" || ultima === null || come === null
      ? errore
      : come.tipo === "respinta"
        ? `La sede non ha accettato la spunta. ${testoRespinta(come.codice)}`
        : come.tipo === "in_attesa"
          ? `Salvato sul telefono: ${ultima.stato === "disponibile" ? "hai" : "manca"} ${ultima.nome}. Parte da solo appena c'è rete.`
          : ultima.stato === "non_disponibile"
            ? `Segnalato in sede: manca ${ultima.nome}.`
            : `Fatto: ${ultima.nome} controllata.`;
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
          <Text style={stili.testo}>{riepilogo(c.items, c.items.filter((v) => dati.inAttesa.has(v.item_id)).length)}</Text>
          {c.items.map((v) => (
            <View key={v.item_id} style={stili.voce}>
              <Text style={stili.nome}>{v.label}</Text>
              <Text style={v.status === "non_disponibile" ? stili.avviso : stili.testo}>Stato: {testoStato(v.status)}</Text>
              {dati.inAttesa.has(v.item_id) && <Text style={stili.testo}>In attesa di invio</Text>}
              <View style={stili.azioni}>
                <Pulsante titolo={`Ce l'ho: ${v.label}`} etichetta="Ce l'ho" disattivo={salvo} onPress={() => void spunta(c.checklist_id, v, "disponibile")} />
                <Pulsante titolo={`Manca: ${v.label}`} etichetta="Manca" disattivo={salvo} onPress={() => void spunta(c.checklist_id, v, "non_disponibile")} />
              </View>
            </View>
          ))}
        </View>
      ))}
      <Pulsante titolo="Aggiornare la checklist" onPress={() => void lavoro.giro()} />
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
