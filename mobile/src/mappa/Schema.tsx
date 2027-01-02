import { useState } from "react";
import { StyleSheet, View } from "react-native";

import { Text } from "../componenti/Testo";
import { chiusa, type Punto, type VoceAgenda } from "../agenda/agenda-pura";
import { colori, raggio, testoBase } from "../tema";
import { disegna, puntoVisita, type GiroDelGiorno } from "./mappa-pura";

const ALTEZZA = 300;
const BORDO = 32;
const SEGNO = 30;

/**
 * Lo schema del giorno: sede, visite numerate e linee nell'ordine del giro. I numeri sono gli stessi dell'elenco sotto, che dice tutto
 * a parole: per chi usa il lettore di schermo il disegno è una sola frase, e i segni non crescono col testo per non coprirsi.
 */
export function Schema({ giorno, visibile, conPercorso, io }: { giorno: readonly GiroDelGiorno<VoceAgenda>[]; visibile: (v: VoceAgenda) => boolean; conPercorso: boolean; io: Punto | null }) {
  const [larghezza, setLarghezza] = useState(0);
  const sedi = giorno.flatMap((g) => (g.giro?.site_coordinates ? [g.giro.site_coordinates] : []));
  const visite = giorno.flatMap((g) => g.tappe).flatMap((t) => { const p = puntoVisita(t.visita); return p === null ? [] : [{ ...t, p }]; });
  // la scala non cambia coi filtri: si calcola su tutto
  const d = disegna([...sedi, ...visite.map((v) => v.p), ...(io ? [io] : [])], larghezza, ALTEZZA, BORDO);
  const mostrate = visite.filter((v) => visibile(v.visita));
  return (
    <View
      style={stili.foglio}
      onLayout={(e) => setLarghezza(e.nativeEvent.layout.width)}
      accessible
      accessibilityRole="image"
      accessibilityLabel={`Schema con ${sedi.length > 0 ? "la sede e " : ""}${mostrate.length === 1 ? "1 visita" : `${mostrate.length} visite`}. L'elenco qui sotto dice le stesse cose.`}
    >
      {d !== null && (
        <>
          {conPercorso && giorno.flatMap(({ giro, tappe }) => {
            if (giro === null) return [];
            const punti = [giro.site_coordinates, ...tappe.map((t) => puntoVisita(t.visita)), giro.site_coordinates].flatMap((p) => (p === null ? [] : [d.dove(p)]));
            return punti.slice(1).map((b, i) => <Linea key={`${giro.id}-${i}`} a={punti[i]!} b={b} />);
          })}
          {sedi.map((p, i) => <Segno key={`s${i}`} p={d.dove(p)} testo="S" stile={stili.sede} chiaro />)}
          {mostrate.map(({ n, visita, p }) => <Segno key={visita.id} p={d.dove(p)} testo={String(n)} stile={chiusa(visita.execution_state) ? stili.conclusa : stili.visita} chiaro={!chiusa(visita.execution_state)} />)}
          {io !== null && <Segno p={d.dove(io)} testo="Io" stile={stili.io} chiaro={false} />}
          <View style={[stili.scala, { width: d.scala.lunga }]} />
          <Text allowFontScaling={false} style={stili.testoScala}>{d.scala.testo}</Text>
          <Text allowFontScaling={false} style={stili.nord}>N ↑</Text>
        </>
      )}
    </View>
  );
}

function Linea({ a, b }: { a: Punto; b: Punto }) {
  const lunga = Math.hypot(b.x - a.x, b.y - a.y);
  return <View style={[stili.linea, { width: lunga, left: (a.x + b.x) / 2 - lunga / 2, top: (a.y + b.y) / 2 - 1, transform: [{ rotate: `${Math.atan2(b.y - a.y, b.x - a.x)}rad` }] }]} />;
}
function Segno({ p, testo, stile, chiaro }: { p: Punto; testo: string; stile: object; chiaro: boolean }) {
  return (
    <View style={[stili.segno, stile, { left: p.x - SEGNO / 2, top: p.y - SEGNO / 2 }]}>
      <Text allowFontScaling={false} style={[stili.numero, chiaro && stili.sulAccento]}>{testo}</Text>
    </View>
  );
}

const stili = StyleSheet.create({
  foglio: { height: ALTEZZA, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, overflow: "hidden", backgroundColor: colori.sfondo },
  linea: { position: "absolute", height: 2, backgroundColor: colori.bordo },
  segno: { position: "absolute", width: SEGNO, height: SEGNO, alignItems: "center", justifyContent: "center", borderWidth: 2, borderColor: colori.accento },
  numero: { color: colori.testo, fontSize: 14, fontWeight: "700" },
  sulAccento: { color: colori.sulAccento },
  sede: { backgroundColor: colori.testo, borderColor: colori.testo },
  visita: { backgroundColor: colori.accento, borderRadius: SEGNO / 2 },
  conclusa: { backgroundColor: colori.sfondo, borderColor: colori.bordo, borderRadius: SEGNO / 2 },
  io: { backgroundColor: colori.sfondo, borderColor: colori.attenzione, borderWidth: 3, borderRadius: raggio },
  scala: { position: "absolute", left: 12, bottom: 10, height: 6, borderWidth: 2, borderTopWidth: 0, borderColor: colori.testo },
  testoScala: { position: "absolute", left: 12, bottom: 18, color: colori.testo, fontSize: testoBase },
  nord: { position: "absolute", right: 12, top: 8, color: colori.testo, fontSize: testoBase, fontWeight: "700" },
});
