// Menu dell'hub (DEC-220): in alto quattro sezioni, Cerca e Impostazioni; sotto, le pagine della sezione aperta. Le ondate
// D2-D4 uniscono le pagine di ogni sezione e quella seconda riga sparisce.
import { CERCA, type Gruppo, gruppiVisibili, IMPOSTAZIONI, SEZIONI, type Chi, type NomeSezione, type Pagina, type Vista } from "../menu/voci";
import { NOMI } from "../testi/parole";
import Icona, { type NomeIcona } from "./Icona";

/** Cio che il numero accanto a una voce dice a parole, per esempio «2 da leggere». */
export type Segnali = Partial<Record<NomeSezione, string>>;

function Nome({ testo, segnale }: { testo: string; segnale: string | undefined }) {
  return <>{testo}{segnale && <> <span className="segnale">({segnale})</span></>}</>;
}

export function Sezioni({ chi, segnali, fermo, apri }: { chi: Chi; segnali: Segnali; fermo: boolean; apri(v: Vista): void }) {
  const voce = (g: Gruppo, icona: NomeIcona, segnale?: string) => (
    <button key={g.nome} type="button" aria-current={g.pagine.some((p) => p === chi.aperta) ? "page" : undefined} disabled={fermo} onClick={() => apri(g.pagine[0]!)}>
      <Icona nome={icona} /><span><Nome testo={g.nome} segnale={segnale} /></span>
    </button>
  );
  const inImpostazioni = chi.aperta === "impostazioni" || IMPOSTAZIONI.some((g) => g.pagine.some((p) => p === chi.aperta));
  return (
    <nav className="sezioni" aria-label="Sezioni">
      {gruppiVisibili(SEZIONI, chi).map((g) => voce(g, g.icona, segnali[g.nome]))}
      <span className="stacco" />
      {gruppiVisibili([CERCA], chi).map((g) => voce(g, "cerca"))}
      <button type="button" aria-current={inImpostazioni ? "page" : undefined} disabled={fermo} onClick={() => apri("impostazioni")}>
        <Icona nome="impostazioni" /><span>Impostazioni</span>
      </button>
    </nav>
  );
}

/** Le pagine della sezione aperta; niente se la sezione e gia una pagina sola. */
export function PagineSezione({ chi, segnali, fermo, apri }: { chi: Chi; segnali: Partial<Record<Pagina, string>>; fermo: boolean; apri(v: Vista): void }) {
  const g = gruppiVisibili([...SEZIONI, ...IMPOSTAZIONI], chi).find((x) => x.pagine.some((p) => p === chi.aperta));
  if (!g || g.pagine.length < 2) return null;
  return (
    <nav className="pagine di-sezione" aria-label={`Pagine di ${g.nome}`}>
      {g.pagine.map((p) => (
        <button key={p} type="button" aria-current={p === chi.aperta ? "page" : undefined} disabled={fermo} onClick={() => apri(p)}>
          <Nome testo={NOMI[p]} segnale={segnali[p]} />
        </button>
      ))}
    </nav>
  );
}
