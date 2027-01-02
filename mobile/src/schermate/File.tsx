import { useEffect, useRef, useState } from "react";
import { Image, Modal, Pressable, StyleSheet, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { Text } from "../componenti/Testo";
import { eFoto, FILE_MASSIMI, genere, peso, statoInUscita, testoRifiuto, type FileLetto, type FileScelto } from "../file/file-pura";
import { apriDocumento, apriFoto, chiudiFoto, scatta, scegliDocumento, scegliFoto, type Scelti } from "../file/telefono";
import { fileVietati } from "../lavoro/lavoro-pura";
import { useLavoro } from "../lavoro/uso";
import type { FileDiRiga } from "../messaggi/messaggi-pura";
import { bersaglioMinimo, colori, raggio, spazio, testoBase } from "../tema";
import { Pulsante } from "./Accesso";

const NON_LETTO: Record<Exclude<FileLetto["tipo"], "ok">, string> = {
  rete: "Questo file non è ancora sul telefono: si apre con la rete.",
  tolto: "Questo file non è più disponibile.",
  errore: "Non riesco ad aprire il file. Riprova.",
};

const NON_CONSENTITO = "Il tuo accesso non consente gli allegati.";

/** I file di un messaggio o di un annuncio. Le foto si vedono qui; gli altri con l'app del telefono che li sa aprire. */
export function ElencoFile({ file }: { file: readonly FileDiRiga[] }) {
  const { lavoro, s } = useLavoro();
  const [apre, setApre] = useState<string | null>(null);
  const [errore, setErrore] = useState<{ id: string; testo: string } | null>(null);
  const [foto, setFoto] = useState<{ id: string; uri: string; nome: string } | null>(null);
  const viva = useRef(true);
  useEffect(() => {
    viva.current = true;
    return () => {
      viva.current = false;
      chiudiFoto();
    };
  }, []);

  async function apri(x: FileDiRiga, nome: string, tipo: string) {
    if (apre !== null) return;
    setApre(x.f.id);
    setErrore(null);
    let testo: string | null = null;
    try {
      const e = x.da === "sede" ? await lavoro.apriFile(x.f) : await lavoro.apriInUscita(x.f.id);
      if (!viva.current) return;
      if (e.tipo !== "ok") testo = x.da === "sede" && fileVietati(s) ? NON_CONSENTITO : NON_LETTO[e.tipo];
      else if (eFoto(tipo)) setFoto({ id: x.f.id, uri: apriFoto(nome, e.dati), nome });
      else if (!(await apriDocumento(nome, tipo, e.dati))) testo = `Sul telefono non c'è un'app che apre questo file (${genere(tipo)}).`;
    } catch {
      testo = NON_LETTO.errore;
    }
    if (!viva.current) return;
    setApre(null);
    if (testo !== null) setErrore({ id: x.f.id, testo });
  }
  function chiudi() {
    setFoto(null);
    chiudiFoto();
  }

  function illeggibile(id: string) {
    chiudi();
    setErrore({ id, testo: "Questa foto è rovinata e non si può vedere." });
  }

  if (file.length === 0) return null;
  const vietati = fileVietati(s);
  return (
    <View style={stili.elenco}>
      {file.map((x) => {
        const [nome, tipo, byte] = x.da === "sede" ? [x.f.name, x.f.media_type, x.f.size_bytes] : [x.f.nome, x.f.tipo, x.f.byte];
        const stato = apre === x.f.id ? "Apertura…" : x.da === "telefono" ? statoInUscita(x.f, s.inInvio === x.f.id) : vietati ? NON_CONSENTITO : s.ricevuti.has(x.f.id) ? "Sul telefono" : "Si apre con la rete";
        const male = x.da === "telefono" && x.f.stato === "rifiutato";
        return (
          <View key={x.f.id}>
            <Pressable accessibilityRole="button" accessibilityLabel={`Aprire ${nome}. ${genere(tipo)}, ${peso(byte)}. ${stato}`} onPress={() => void apri(x, nome, tipo)} style={({ pressed }) => [stili.file, pressed && stili.premuto]}>
              <Text style={stili.nome}>{nome}</Text>
              <Text style={male ? stili.errore : stili.testo}>
                {genere(tipo)}, {peso(byte)}. {stato}
              </Text>
            </Pressable>
            {errore?.id === x.f.id && (
              <Text style={stili.errore} accessibilityLiveRegion="polite">
                {errore.testo}
              </Text>
            )}
          </View>
        );
      })}
      <Modal visible={foto !== null} animationType="none" onRequestClose={chiudi}>
        <SafeAreaView style={stili.foto}>
          {foto !== null && <Image source={{ uri: foto.uri }} onError={() => illeggibile(foto.id)} style={stili.immagine} resizeMode="contain" accessible accessibilityLabel={foto.nome} />}
          <Pulsante titolo="Chiudere" onPress={chiudi} />
        </SafeAreaView>
      </Modal>
    </View>
  );
}

/** I file scelti per il messaggio che si sta scrivendo. */
export function FileScelti({ file, bloccato, togli }: { file: readonly FileScelto[]; bloccato: boolean; togli: (i: number) => void }) {
  return file.map((f, i) => (
    <View key={`${i} ${f.nome}`} style={stili.scelto}>
      <Text style={[stili.testo, stili.largo]} numberOfLines={2}>
        {f.nome}, {peso(f.dati.length)}
      </Text>
      <Pressable accessibilityRole="button" accessibilityLabel={`Togliere ${f.nome}`} disabled={bloccato} onPress={() => togli(i)} style={stili.togli}>
        <Text style={stili.accento}>Togliere</Text>
      </Pressable>
    </View>
  ));
}

/** Da dove prendere il file. Prende il posto del testo, così resta tutto a portata di pollice. */
export function ScegliFile({ posti, fuso, presi, chiudi }: { /** Quanti se ne possono ancora aggiungere. */ posti: number; fuso: string; presi: (file: readonly FileScelto[], errore: string | null) => void; chiudi: () => void }) {
  const { lavoro } = useLavoro();
  const [inCorso, setInCorso] = useState(false);
  const quando = () => ({ adesso: lavoro.adesso(), fuso });
  async function prendi(come: () => Promise<Scelti | null>) {
    if (inCorso) return;
    setInCorso(true);
    try {
      const r = await come();
      if (r === null) return presi([], "Per scattare una foto devi consentire la fotocamera a HCM nelle impostazioni del telefono. Puoi anche scegliere una foto già fatta.");
      const troppi = r.file.length > posti ? [`Al massimo ${FILE_MASSIMI} file per messaggio: gli altri non sono stati aggiunti.`] : [];
      const testi = [...new Set(r.scartati.map(testoRifiuto)), ...troppi];
      presi(r.file.slice(0, posti), testi.length === 0 ? null : testi.join(" "));
    } catch {
      presi([], "Non riesco a prendere il file. Riprova.");
    } finally {
      setInCorso(false);
    }
  }
  return (
    <>
      <Pulsante secondario titolo="Scattare una foto" disabilitato={inCorso} onPress={() => void prendi(() => scatta(quando()))} />
      <Pulsante secondario titolo="Scegliere una foto" disabilitato={inCorso} onPress={() => void prendi(() => scegliFoto(posti, quando()))} />
      <Pulsante secondario titolo="Scegliere un documento" disabilitato={inCorso} onPress={() => void prendi(() => scegliDocumento(quando()))} />
      <Pulsante secondario titolo="Annullare" disabilitato={inCorso} onPress={chiudi} />
    </>
  );
}

const stili = StyleSheet.create({
  elenco: { gap: spazio.s },
  file: { justifyContent: "center", gap: 4, minHeight: bersaglioMinimo, padding: spazio.s + 4, borderWidth: 1, borderColor: colori.accento, borderRadius: raggio },
  premuto: { opacity: 0.7 },
  nome: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
  testo: { color: colori.testo, fontSize: testoBase },
  errore: { color: colori.errore, fontSize: testoBase, fontWeight: "700" },
  foto: { flex: 1, gap: spazio.m, padding: spazio.m, backgroundColor: colori.sfondo },
  immagine: { flex: 1, width: "100%" },
  scelto: { flexDirection: "row", alignItems: "center", gap: spazio.s },
  largo: { flex: 1 },
  togli: { justifyContent: "center", minHeight: bersaglioMinimo, paddingHorizontal: spazio.s },
  accento: { color: colori.accento, fontSize: testoBase, fontWeight: "700" },
});
