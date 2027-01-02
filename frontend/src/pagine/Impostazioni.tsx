// Impostazioni (DEC-220): cio che si cambia una volta ogni tanto, in sei voci. Ognuno vede solo quelle del suo ruolo.
import Icona from "../componenti/Icona";
import { gruppiVisibili, IMPOSTAZIONI, type Chi, type Pagina } from "../menu/voci";

export default function Impostazioni({ chi, apri }: { chi: Chi; apri(p: Pagina): void }) {
  return (
    <section aria-labelledby="titolo-impostazioni">
      <h1 id="titolo-impostazioni">Impostazioni</h1>
      <ul className="righe">
        {gruppiVisibili(IMPOSTAZIONI, chi).map((g, i) => (
          <li key={g.nome}>
            <button type="button" aria-describedby={`impostazioni-${i}`} aria-label={g.nome} onClick={() => apri(g.pagine[0]!)}>
              <span><strong>{g.nome}</strong><span id={`impostazioni-${i}`} className="aiuto">{g.spiega}</span></span>
              <Icona nome="avanti" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
