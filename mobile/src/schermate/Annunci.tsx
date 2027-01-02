import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import { useIsFocused } from "@react-navigation/native";
import { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, RefreshControl, ScrollView, StyleSheet } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Text } from "../componenti/Testo";
import { ora } from "../agenda/date-pura";
import { useAdesso, useRilettura } from "../agenda/usoAgenda";
import { firma, unisciArchivio, validita, type Annuncio as Dati, type AnnuncioIntero } from "../annunci/annunci-pura";
import { quantiAllegati } from "../file/file-pura";
import { annunciVisti, type Problema } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import type { Rotte } from "../rotte";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { ElencoFile } from "./File";

const TITOLO_SCADUTO = "Il lavoro senza rete non è più valido: collegati a internet per rivedere gli annunci.";
const PERCHE: Record<Exclude<Problema, null>, string> = {
  rete: "Senza rete gli annunci non si caricano: riprova quando c'è connessione.",
  negato: "Non hai accesso agli annunci. Se ti serve qualcosa, chiama la sede.",
  errore: "Annunci non disponibili. Riprova più tardi.",
};

/** Gli annunci della sede di adesso (UI-CHT-08): prima quelli che valgono, anche senza rete; l'archivio su richiesta. */
export function Annunci({ navigation }: NativeStackScreenProps<Rotte, "Annunci">) {
  const { lavoro, s } = useLavoro();
  useAdesso();
  const davanti = useIsFocused();
  const bordi = useSafeAreaInsets();
  const [tira, setTira] = useState(false);
  const [tirate, setTirate] = useState(0);
  useRilettura(davanti, useCallback(() => lavoro.aggiornaAnnunci(), [lavoro]));
  const visibile = lavoro.visibilita() === "tutto";
  const dati = visibile ? (s.annunci?.dati ?? null) : null;
  const sede = dati?.site ?? null;
  const fuso = sede?.timezone ?? lavoro.fuso();
  const { attivi, scaduti } = annunciVisti(s, lavoro.adesso());
  const apri = (id: string) => navigation.navigate("Annuncio", { id });
  const rileggi = () => lavoro.aggiornaAnnunci(true);
  return (
    <ScrollView
      style={stili.cornice}
      contentContainerStyle={[stili.pagina, { paddingBottom: spazio.m + bordi.bottom }]}
      refreshControl={<RefreshControl refreshing={tira} onRefresh={() => { setTira(true); setTirate((n) => n + 1); void rileggi().finally(() => setTira(false)); }} />}
    >
      {!visibile && <Text style={stili.avviso}>{TITOLO_SCADUTO}</Text>}
      {visibile && dati === null && <Text style={s.problemaAnnunci === null ? stili.testo : stili.avviso}>{s.problemaAnnunci === null ? "Caricamento degli annunci…" : PERCHE[s.problemaAnnunci]}</Text>}
      {dati !== null && (s.problemaAnnunci === "rete" || s.problemaAnnunci === "errore") && <Text style={stili.avviso}>{s.problemaAnnunci === "rete" ? "Senza rete" : "Aggiornamento non riuscito"}: annunci delle {ora(s.annunci!.alle, fuso)}.</Text>}
      {(s.problemaAnnunci === "rete" || s.problemaAnnunci === "errore") && <Pulsante titolo="Riprovare" secondario onPress={() => void rileggi()} />}
      {dati !== null && sede === null && <Text style={stili.testo}>Il tuo accesso non è collegato a un operatore. Chiama la sede.</Text>}
      {sede !== null && (
        <>
          <Text style={stili.titolo} accessibilityRole="header">Annunci della sede {sede.site_name}</Text>
          {attivi.length === 0 && <Text style={stili.testo}>Nessun annuncio adesso.</Text>}
          {attivi.map((a) => <Voce key={a.id} a={a} nuovo={a.nuovo} fuso={fuso} adesso={lavoro.adesso()} apri={apri} />)}
          <Archivio key={sede.site_id} giro={`${tirate} ${dati!.items.map((a) => a.id).join()}`} scaduti={scaduti} fuso={fuso} apri={apri} />
        </>
      )}
    </ScrollView>
  );
}

function Voce({ a, nuovo, fuso, adesso, apri }: { a: Dati; nuovo: boolean; fuso: string; adesso: number; apri: (id: string) => void }) {
  const righe = [nuovo ? "Da leggere" : null, firma(a, fuso), validita(a, fuso, adesso), a.attachments?.length ? quantiAllegati(a.attachments.length) : null].filter((x): x is string => x !== null);
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={[a.title, ...righe].join(". ")} onPress={() => apri(a.id)} style={({ pressed }) => [stili.voce, pressed && stili.premuta]}>
      <Text style={stili.nome}>{a.title}</Text>
      {righe.map((r) => <Text key={r} style={nuovo && r === "Da leggere" ? stili.avviso : stili.testo}>{r}</Text>)}
      <Text style={stili.testo} numberOfLines={2}>{a.preview}</Text>
    </Pressable>
  );
}

/** Quelli che non valgono più. Si caricano quando li si chiede e non restano sul telefono; gli scaduti da poco possono esserci già. */
function Archivio({ scaduti, fuso, giro, apri }: { scaduti: readonly Dati[]; fuso: string; /** Cambia quando qualcosa può essere finito in archivio: si rilegge l'inizio. */ giro: string; apri: (id: string) => void }) {
  const { lavoro } = useLavoro();
  const [letti, setLetti] = useState<ReturnType<typeof unisciArchivio> | null>(null);
  const [stato, setStato] = useState<"chiuso" | "in_corso" | "aperto" | Exclude<Problema, null>>("chiuso");
  const viva = useRef(true);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const ultima = useRef(0);
  const fallita = useRef<string | undefined>(undefined);
  /** Senza `prima`: l'inizio dell'archivio. */
  const leggi = useCallback(async (prima?: string) => {
    const questa = ++ultima.current;
    setStato("in_corso");
    const e = await lavoro.archivioAnnunci(prima);
    if (!viva.current || questa !== ultima.current) return;
    if (e.tipo !== "ok") {
      fallita.current = prima;
      return setStato(e.tipo === "rete" ? "rete" : e.stato === 403 ? "negato" : "errore");
    }
    setLetti((x) => (prima === undefined || x === null ? unisciArchivio(x, e.dati) : { voci: [...x.voci, ...e.dati.items], altri: e.dati.has_more }));
    setStato("aperto");
  }, [lavoro]);
  const visto = useRef(giro);
  useEffect(() => {
    if (visto.current === giro) return;
    visto.current = giro;
    if (stato !== "chiuso") void leggi();
  }, [giro, stato, leggi]);
  const voci = letti?.voci ?? [];
  const tutti = [...scaduti.filter((a) => !voci.some((x) => x.id === a.id)), ...voci];
  const mostra = stato !== "chiuso";
  const male = stato === "rete" || stato === "errore" || stato === "negato";
  return (
    <>
      {mostra && <Text style={stili.titolo} accessibilityRole="header">Archivio</Text>}
      {mostra && tutti.map((a) => <Voce key={a.id} a={a} nuovo={false} fuso={fuso} adesso={lavoro.adesso()} apri={apri} />)}
      {stato === "aperto" && tutti.length === 0 && <Text style={stili.testo}>Nessun annuncio in archivio.</Text>}
      {male && <Text style={stili.avviso} accessibilityLiveRegion="polite">{stato === "rete" ? "L'archivio si legge solo con la rete. Riprova quando c'è connessione." : PERCHE[stato]}</Text>}
      {(stato !== "aperto" || letti?.altri === true) && (
        <Pulsante secondario disabilitato={stato === "in_corso"} titolo={stato === "in_corso" ? "Caricamento…" : stato === "chiuso" ? "Vedere l'archivio" : male ? "Riprovare" : "Annunci precedenti"} onPress={() => void leggi(male ? fallita.current : letti?.voci.at(-1)?.id)} />
      )}
    </>
  );
}

/** Un annuncio intero. Averlo davanti lo segna come aperto, senza nessuna conferma da dare. */
export function Annuncio({ route }: NativeStackScreenProps<Rotte, "Annuncio">) {
  const { id } = route.params;
  const { lavoro, s } = useLavoro();
  useAdesso();
  const davanti = useIsFocused();
  const bordi = useSafeAreaInsets();
  const visibile = lavoro.visibilita() === "tutto";
  const sede = s.annunci?.dati.site ?? null;
  const fuso = sede?.timezone ?? lavoro.fuso();
  const [letto, setLetto] = useState<{ sede: string | undefined; elencato: boolean; dati: AnnuncioIntero } | null>(null);
  const [problema, setProblema] = useState<"rete" | "errore" | "tolto" | null>(null);
  const [riprova, setRiprova] = useState(0);
  const voce = s.annunci?.dati.items.find((a) => a.id === id);
  const testo = s.testiAnnunci.get(id);
  const elencato = useRef(false);
  elencato.current = voce !== undefined;
  // dall'archivio, o archiviato mentre lo si leggeva: allora si rilegge, perché quello di prima lo dava ancora valido; se intanto si
  // cambia sede non resta davanti
  const buono = letto !== null && letto.sede === sede?.site_id && !(letto.elencato && voce === undefined);
  const dati: AnnuncioIntero | null = !visibile ? null : voce !== undefined && testo !== undefined ? { ...voce, body: testo } : buono ? letto.dati : null;
  const serve = visibile && dati === null;
  useEffect(() => {
    if (!serve) return;
    let viva = true;
    setProblema(null);
    void lavoro.annuncioIntero(id).then((e) => {
      if (!viva) return;
      if (e.tipo === "ok") setLetto({ sede: sede?.site_id, elencato: elencato.current, dati: e.dati });
      else setProblema(e.tipo === "rete" ? "rete" : e.stato === 404 || e.stato === 403 ? "tolto" : "errore");
    }, () => viva && setProblema("errore"));
    return () => { viva = false; };
  }, [lavoro, id, serve, sede?.site_id, riprova]);
  const pronto = dati !== null && davanti;
  useEffect(() => {
    if (pronto && dati !== null) void lavoro.annuncioAperto(dati);
  }, [lavoro, id, pronto]);
  const vale = dati === null ? null : validita(dati, fuso, lavoro.adesso());
  return (
    <ScrollView style={stili.cornice} contentContainerStyle={[stili.pagina, { paddingBottom: spazio.m + bordi.bottom }]}>
      {!visibile && <Text style={stili.avviso}>{TITOLO_SCADUTO}</Text>}
      {serve && problema === null && <Text style={stili.testo}>Caricamento dell'annuncio…</Text>}
      {serve && problema !== null && <Text style={stili.avviso} accessibilityLiveRegion="polite">{problema === "rete" ? "Il testo di questo annuncio non è sul telefono: si legge con la rete." : problema === "tolto" ? "Questo annuncio non è fra quelli della sede in cui lavori adesso." : "Annuncio non disponibile. Riprova più tardi."}</Text>}
      {serve && (problema === "rete" || problema === "errore") && <Pulsante titolo="Riprovare" secondario onPress={() => setRiprova((n) => n + 1)} />}
      {dati !== null && (
        <>
          <Text style={stili.titolo} accessibilityRole="header">{dati.title}</Text>
          <Text style={stili.testo}>{firma(dati, fuso)}</Text>
          {vale !== null && <Text style={stili.nome}>{vale}</Text>}
          <Text style={stili.testo} selectable>{dati.body}</Text>
          <ElencoFile file={(dati.attachments ?? []).map((f) => ({ da: "sede", f }))} />
          <Text style={stili.piccolo}>Agli annunci non si risponde. Per una domanda scrivi all'ufficio dalla Chat. La sede vede chi ha aperto l'annuncio e quando.</Text>
        </>
      )}
    </ScrollView>
  );
}

const stili = StyleSheet.create({
  cornice: { flex: 1, backgroundColor: colori.sfondo },
  pagina: { flexGrow: 1, gap: spazio.m, padding: spazio.m, backgroundColor: colori.sfondo },
  titolo: { color: colori.testo, fontSize: 18, fontWeight: "700" },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  piccolo: { color: colori.testo, fontSize: 14 },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  voce: { gap: 4, minHeight: bersaglioMinimo, padding: spazio.m, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  premuta: { opacity: 0.7 },
});
