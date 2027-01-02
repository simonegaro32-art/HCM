import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from "react-native";

import { Text, TextInput } from "../componenti/Testo";
import { aperta, chiusa, ferma, filtra, giorniVista, leggiAgenda, orario, periodo, previsto, prossima, sposta, testoStato, type Agenda as Dati, type Filtro, type Vista, type VoceAgenda } from "../agenda/agenda-pura";
import { GIORNI_BREVI, giornoLungo, meseLungo, oggiIn, ora } from "../agenda/date-pura";
import { useAdesso, useRilettura } from "../agenda/usoAgenda";
import { URL_API } from "../config";
import { proietta, type Segni } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import { useAzioniSessione } from "../stato";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";
import { Segno } from "./Lavoro";

const VISTE: readonly (readonly [Vista, string])[] = [["giorno", "Giorno"], ["settimana", "Settimana"], ["mese", "Mese"]];
const FILTRI: readonly (readonly [Filtro, string])[] = [["tutte", "Tutte"], ["da_fare", "Da fare"], ["concluse", "Concluse"]];

type VoceVista = VoceAgenda & Segni;
interface Letta { chiave: string; dati: Dati; alle: number }

/**
 * L'agenda dell'operatore (W-APP-003): giorno, settimana e mese, in sola lettura. I giorni da ieri ai prossimi 7 arrivano dalla copia
 * sul telefono, che si aggiorna da sola ogni 30 secondi (W-HUB-031) e resta anche senza rete (W-APP-010); gli altri si leggono
 * quando si guardano. Se il permesso non c'è più, i dati si tolgono dallo schermo.
 */
export function Agenda({ attiva, apri, segnala }: { attiva: boolean; apri: (id: string) => void; segnala: () => void }) {
  const { gestore } = useAzioniSessione();
  const { lavoro, s } = useLavoro();
  useAdesso();
  const adesso = lavoro.adesso();
  const [vista, setVista] = useState<Vista>("giorno");
  const [scelto, setScelto] = useState<string | null>(null); // null = oggi, anche dopo mezzanotte
  const [letta, setLetta] = useState<Letta | null>(null);
  const [problemaLettura, setProblema] = useState<"rete" | "errore" | "negato" | null>(null);
  const [tira, setTira] = useState(false);
  const [cercaAperta, setCercaAperta] = useState(false);
  const [cerca, setCerca] = useState("");
  const [filtro, setFiltro] = useState<Filtro>("tutte");

  const fuso = lavoro.fuso();
  const oggi = oggiIn(fuso, adesso);
  const giorno = scelto ?? oggi;
  const p = periodo(vista, giorno, oggi);
  const chiave = p === undefined ? "" : `${p.da}/${p.a}`;
  const chiaveAttuale = useRef(chiave);
  chiaveAttuale.current = chiave;
  const finestra = lavoro.finestra();
  const dallaCopia = p !== undefined && p.da >= finestra.da && p.a <= finestra.a;

  const turno = useRef(0); // una risposta vecchia non copre una più nuova
  const carica = useCallback(async () => {
    if (chiave === "") return;
    const mio = ++turno.current;
    const [da, a] = chiave.split("/") as [string, string];
    const e = await leggiAgenda((u, i) => gestore.sessione.fetch(u, i), URL_API, da, a);
    if (chiaveAttuale.current !== chiave || mio !== turno.current) return; // intanto si è cambiato periodo o riletto
    if (e.tipo === "ok") {
      setLetta({ chiave, dati: e.dati, alle: Date.now() });
      setProblema(null);
    } else if (e.tipo === "rete") setProblema("rete");
    else if (e.stato === 403) {
      setLetta(null);
      setProblema("negato");
    } else setProblema("errore");
  }, [chiave, gestore]);
  useRilettura(attiva && !dallaCopia, carica); // la copia si rilegge da sola
  const riprova = () => (dallaCopia ? lavoro.giro() : carica());
  useEffect(() => setProblema(null), [chiave]);

  const visibilita = lavoro.visibilita();
  const problema = dallaCopia ? s.problema : problemaLettura;
  const propria = !dallaCopia && letta?.chiave === chiave ? letta : null;
  // fuori dai giorni della copia, senza rete, si mostra almeno la parte che c'è
  const parziale = !dallaCopia && propria === null && problema === "rete" && s.agenda !== null && p !== undefined;
  const fonte = dallaCopia || parziale ? s.agenda : propria;
  const { da, a } = p ?? { da: "", a: "" };
  const voci = useMemo(() => {
    if (fonte === null || visibilita === "nulla") return null;
    const tutte = fonte.dati.items.filter((v) => v.service_date >= da && v.service_date <= a).map((v) => proietta(s, { dati: v, alle: fonte.alle }));
    return visibilita === "tutto" ? tutte : tutte.filter((v) => aperta(v.execution_state));
  }, [fonte, visibilita, s, da, a]);
  const visibili = useMemo(() => filtra(voci ?? [], cerca, filtro), [voci, cerca, filtro]);
  const perGiorno = useMemo(() => {
    const m = new Map<string, VoceVista[]>();
    for (const v of visibili) m.set(v.service_date, [...(m.get(v.service_date) ?? []), v]);
    return m;
  }, [visibili]);
  const giorni = giorniVista(vista, giorno);
  const inCerca = cerca.trim() !== "" || filtro !== "tutte";
  // si indica solo se si guarda un periodo che comprende oggi: altrove «prossima» vorrebbe dire un'altra cosa
  const prox = giorni.includes(oggi) && !inCerca ? prossima(voci ?? [], adesso, oggi) : undefined;
  const altrove = prox !== undefined && !giorni.includes(prox.service_date) ? prox : undefined;
  const mostrate = giorni.reduce((n, g) => n + (perGiorno.get(g)?.length ?? 0), 0);
  const titolo = vista === "giorno" ? `${giorno === oggi ? "Oggi, " : ""}${giornoLungo(giorno)}` : vista === "settimana" ? `Dal ${giornoLungo(giorni[0]!)} al ${giornoLungo(giorni[6]!)}` : meseLungo(giorno);

  return (
    <ScrollView
      contentContainerStyle={stili.pagina}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        <RefreshControl
          refreshing={tira}
          onRefresh={() => {
            setTira(true);
            void riprova().finally(() => setTira(false));
          }}
        />
      }
    >
      <Scelte voci={VISTE} valore={vista} cambia={setVista} />
      <Text style={stili.titolo} accessibilityRole="header">
        {titolo}
      </Text>
      <View style={stili.riga}>
        <Piccolo titolo="Prima" onPress={() => setScelto(sposta(vista, giorno, -1))} />
        <Piccolo titolo="Oggi" onPress={() => setScelto(null)} />
        <Piccolo titolo="Dopo" onPress={() => setScelto(sposta(vista, giorno, 1))} />
      </View>
      <Piccolo titolo={cercaAperta ? "Chiudere la ricerca" : "Cerca e filtra"} onPress={() => { setCercaAperta(!cercaAperta); setCerca(""); setFiltro("tutte"); }} />
      <Piccolo titolo="Segnalare un imprevisto" onPress={segnala} />
      {cercaAperta && (
        <View style={stili.gruppo}>
          <Text style={stili.nome}>Paziente, prestazione o indirizzo</Text>
          <TextInput accessibilityLabel="Paziente, prestazione o indirizzo" style={stili.campo} value={cerca} onChangeText={setCerca} autoCorrect={false} maxLength={80} />
          <Scelte voci={FILTRI} valore={filtro} cambia={setFiltro} />
        </View>
      )}

      {visibilita === "nulla" && problema !== "negato" && <Text style={stili.avviso}>Il lavoro senza rete non è più valido: collegati a internet per rivedere l'agenda.</Text>}
      {visibilita === "solo_aperta" && <Text style={stili.avviso}>Il lavoro senza rete è scaduto: puoi solo terminare la visita aperta. Collegati a internet.</Text>}
      {problema === "rete" && visibilita !== "nulla" && voci === null && <Text style={stili.avviso}>Senza rete l'agenda non si carica: riprova quando c'è connessione.</Text>}
      {parziale && voci !== null && s.agenda !== null && (
        <Text style={stili.avviso}>
          Senza rete si vedono solo le visite da {giornoLungo(s.agenda.finestra.da)} a {giornoLungo(s.agenda.finestra.a)}.
        </Text>
      )}
      {propria !== null && problema === "rete" && <Text style={stili.avviso}>Senza rete: questi dati sono delle {ora(propria.alle, fuso)}.</Text>}
      {problema === "errore" && <Text style={stili.avviso}>{voci !== null && fonte !== null ? `Aggiornamento non riuscito: questi dati sono delle ${ora(fonte.alle, fuso)}.` : "Agenda non disponibile. Riprova più tardi."}</Text>}
      {problema === "negato" && <Text style={stili.avviso}>Non hai più accesso all'agenda. Chiama la sede.</Text>}
      {problema !== null && <Pulsante titolo="Riprovare" secondario onPress={() => void riprova()} />}
      {fonte?.dati.truncated === true && <Text style={stili.avviso}>Ci sono troppe visite per mostrarle tutte: guarda un periodo più breve.</Text>}

      {p === undefined ? (
        <Text style={stili.testo}>L'agenda mostra da 31 giorni fa fino ai prossimi 90 giorni.</Text>
      ) : voci === null ? (
        problema === null && visibilita !== "nulla" && <Text style={stili.testo}>Caricamento dell'agenda…</Text>
      ) : vista === "mese" ? (
        <Mese giorni={giorni} mese={giorno.slice(0, 7)} oggi={oggi} perGiorno={perGiorno} apri={(g) => { setScelto(g === oggi ? null : g); setVista("giorno"); }} />
      ) : (
        <>
          {mostrate === 0 && <Text style={stili.testo}>{inCerca ? "Nessuna visita corrisponde alla ricerca." : vista === "giorno" ? "Nessuna visita in questo giorno." : "Nessuna visita in questa settimana."}</Text>}
          {giorni.map((g) => {
            const del = perGiorno.get(g);
            if (del === undefined) return null;
            return (
              <View key={g} style={stili.gruppo}>
                {vista === "settimana" && (
                  <Text style={stili.sottotitolo} accessibilityRole="header">
                    {giornoLungo(g)}
                  </Text>
                )}
                {del.map((v) => (
                  <Scheda key={v.id} v={v} prossima={v.id === prox?.id} apri={apri} />
                ))}
              </View>
            );
          })}
          {altrove !== undefined && (
            <View style={stili.gruppo}>
              <Text style={stili.sottotitolo} accessibilityRole="header">
                {altrove.service_date < oggi ? "Ancora da chiudere" : "Poi"}, {giornoLungo(altrove.service_date)}
              </Text>
              <Scheda v={altrove} prossima apri={apri} />
            </View>
          )}
        </>
      )}
    </ScrollView>
  );
}

function Scheda({ v, prossima: evidenza, apri }: { v: VoceVista; prossima: boolean; apri: (id: string) => void }) {
  const alle = previsto(v);
  const stato = testoStato(v.execution_state);
  const chi = v.patient_name ?? "Paziente non visibile";
  const nota = aperta(v.execution_state) ? "Visita aperta" : "Prossima visita";
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${evidenza ? `${nota}. ` : ""}${orario(v)}, ${chi}, ${v.service_name}. ${stato}. ${ferma(v) !== null ? "Non cominciare, chiama la sede. " : ""}${v.modified ? "Modificata dalla sede. " : ""}${v.inAttesa > 0 ? "In attesa di invio. " : ""}${v.daControllare.length > 0 ? "Registrazione non accettata. " : ""}${v.priority === "urgente" ? "Urgente. " : ""}${v.address}, ${v.city}`}
      onPress={() => apri(v.id)}
      style={({ pressed }) => [stili.scheda, evidenza && stili.evidenza, pressed && stili.premuta]}
    >
      {evidenza && <Text style={stili.accento}>{nota}</Text>}
      <Text style={stili.ora}>{orario(v)}</Text>
      {alle !== undefined && !chiusa(v.execution_state) && <Text style={stili.avviso}>Inizio previsto alle {ora(alle, v.timezone)}</Text>}
      <Text style={stili.nome}>{chi}</Text>
      <Text style={stili.testo}>{v.service_name}</Text>
      <Text style={stili.testo}>
        {v.address}, {v.city}
      </Text>
      <Text style={v.execution_state === "non_eseguita" || v.execution_state === "interrotta" ? stili.avviso : stili.testo}>
        {v.priority === "urgente" ? "Urgente · " : ""}
        {stato}
      </Text>
      <Segno v={v} />
    </Pressable>
  );
}

function Mese(p: { giorni: string[]; mese: string; oggi: string; perGiorno: Map<string, VoceVista[]>; apri: (g: string) => void }) {
  const settimane = Array.from({ length: 6 }, (_, i) => p.giorni.slice(i * 7, i * 7 + 7));
  return (
    <View>
      <View style={stili.settimana}>
        {GIORNI_BREVI.map((g) => (
          <Text key={g} style={stili.intestazione}>
            {g}
          </Text>
        ))}
      </View>
      {settimane.map((s) => (
        <View key={s[0]} style={stili.settimana}>
          {s.map((g) => {
            const n = p.perGiorno.get(g)?.length ?? 0;
            return (
              <Pressable
                key={g}
                accessibilityRole="button"
                accessibilityLabel={`${giornoLungo(g)}, ${n === 0 ? "nessuna visita" : n === 1 ? "1 visita" : `${n} visite`}`}
                onPress={() => p.apri(g)}
                style={[stili.casella, g === p.oggi && stili.casellaOggi]}
              >
                <Text style={[stili.testo, g.slice(0, 7) !== p.mese && stili.fuoriMese, g === p.oggi && stili.nome]}>{Number(g.slice(8))}</Text>
                <Text style={[stili.conta, n === 0 && stili.contaVuota]}>{n === 0 ? " " : n}</Text>
              </Pressable>
            );
          })}
        </View>
      ))}
      <Text style={[stili.testo, stili.spiega]}>Il numero su fondo verde dice quante visite hai quel giorno. Tocca un giorno per aprirlo.</Text>
    </View>
  );
}

export function Scelte<T extends string>(p: { voci: readonly (readonly [T, string])[]; valore: T; cambia: (v: T) => void }) {
  return (
    <View style={stili.riga}>
      {p.voci.map(([v, etichetta]) => (
        <Piccolo key={v} titolo={etichetta} scelto={v === p.valore} onPress={() => p.cambia(v)} />
      ))}
    </View>
  );
}

export function Piccolo(p: { titolo: string; scelto?: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={p.titolo} accessibilityState={p.scelto === undefined ? {} : { selected: p.scelto }} onPress={p.onPress} style={({ pressed }) => [stili.piccolo, p.scelto === true && stili.piccoloScelto, pressed && stili.premuta]}>
      <Text style={[stili.testo, p.scelto === true && stili.sulAccento]}>{p.titolo}</Text>
    </Pressable>
  );
}

const stili = StyleSheet.create({
  pagina: { gap: spazio.m, padding: spazio.m },
  gruppo: { gap: spazio.s },
  riga: { flexDirection: "row", gap: spazio.s },
  titolo: { color: colori.testo, fontSize: 22, fontWeight: "700" },
  sottotitolo: { color: colori.testo, fontSize: 18, fontWeight: "700", marginTop: spazio.s },
  nome: { color: colori.testo, fontSize: testoBase, fontWeight: "700" },
  ora: { color: colori.testo, fontSize: 20, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  accento: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
  sulAccento: { color: colori.sulAccento, fontWeight: "700" },
  avviso: { color: colori.attenzione, fontSize: testoBase, fontWeight: "700" },
  campo: { borderColor: colori.bordo, borderRadius: raggio, borderWidth: 1, color: colori.testo, fontSize: testoBase, minHeight: bersaglioMinimo, paddingHorizontal: spazio.m },
  scheda: { borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio, padding: spazio.m, gap: 4 },
  evidenza: { borderColor: colori.accento, borderWidth: 3 },
  premuta: { opacity: 0.7 },
  piccolo: { flexGrow: 1, minHeight: bersaglioMinimo, alignItems: "center", justifyContent: "center", paddingHorizontal: spazio.s, borderWidth: 1, borderColor: colori.bordo, borderRadius: raggio },
  piccoloScelto: { backgroundColor: colori.accento, borderColor: colori.accento },
  settimana: { flexDirection: "row" },
  intestazione: { flex: 1, textAlign: "center", color: colori.testo, fontSize: testoBase },
  casella: { flex: 1, minHeight: 60, alignItems: "center", justifyContent: "center", borderTopWidth: 1, borderColor: colori.bordo, gap: 2 },
  casellaOggi: { borderWidth: 2, borderColor: colori.accento, borderRadius: raggio },
  fuoriMese: { color: colori.bordo },
  conta: { minWidth: 28, textAlign: "center", borderRadius: raggio, backgroundColor: colori.accento, color: colori.sulAccento, fontSize: testoBase, fontWeight: "700" },
  contaVuota: { backgroundColor: "transparent" },
  spiega: { marginTop: spazio.s },
});
