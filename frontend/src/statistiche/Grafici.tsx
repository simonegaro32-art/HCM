// Grafici delle statistiche (STAT-018, UI-PR-04): disegno nostro, una serie sola, un colore solo. I numeri stanno sempre anche in tabella o
// accanto alla barra, a parole: il disegno non aggiunge dati. Un valore che manca non è uno zero: niente barra, e la linea si interrompe.

export interface Barra { nome: string; valore: number | null; testo: string; nota?: string }
export function Barre({ titolo, righe }: { titolo: string; righe: Barra[] }) {
  const numeri = righe.flatMap((r) => (r.valore === null ? [] : [r.valore]));
  const basso = Math.min(0, ...numeri), alto = Math.max(0, ...numeri);
  const x = (v: number) => (alto === basso ? 0 : (100 * (v - basso)) / (alto - basso));
  return (
    <figure className="grafico">
      <figcaption>{titolo}</figcaption>
      <ul className="barre">
        {righe.map((r, i) => (
          <li key={`${r.nome}-${i}`}>
            <span>{r.nome}</span>
            <svg aria-hidden="true" focusable="false">
              {r.valore !== null && r.valore !== 0 && <rect className="barra" x={`${x(Math.min(0, r.valore))}%`} width={`${x(Math.max(0, r.valore)) - x(Math.min(0, r.valore))}%`} height="100%" rx="2" />}
              <line className="asse" x1={`${x(0)}%`} x2={`${x(0)}%`} y1="0" y2="100%" />
            </svg>
            <span><strong>{r.testo}</strong>{r.nota && <span className="aiuto"> {r.nota}</span>}</span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

/** Passi tondi (1, 2 o 5 per una potenza di dieci) che coprono da `basso` ad `alto`, zero compreso. */
export function tacche(basso: number, alto: number): number[] {
  const ampio = Math.max(0, alto) - Math.min(0, basso) || 1;
  const grezzo = ampio / 4, potenza = 10 ** Math.floor(Math.log10(grezzo));
  const passo = ([1, 2, 5, 10].find((k) => k * potenza >= grezzo - 1e-9) ?? 10) * potenza;
  const primo = Math.floor(Math.min(0, basso) / passo + 1e-9), ultimo = Math.ceil(Math.max(0, alto) / passo - 1e-9);
  return Array.from({ length: Math.max(ultimo, primo + 1) - primo + 1 }, (_, i) => Number(((primo + i) * passo).toPrecision(12)));
}

/** `aperto`: il numero può ancora cambiare o è parziale, e il punto si disegna vuoto. */
export interface Punto { breve: string; nome: string; valore: number | null; testo: string; aperto: boolean }
const L = 720, H = 240, SX = 64, DX = 16, SU = 16, GIU = 32;
export function Linea({ titolo, punti, scrivi }: { titolo: string; punti: Punto[]; scrivi: (v: number) => string }) {
  const numeri = punti.flatMap((p) => (p.valore === null ? [] : [p.valore]));
  const y0 = tacche(Math.min(0, ...numeri), Math.max(0, ...numeri));
  const basso = y0[0]!, alto = y0[y0.length - 1]!;
  const passo = (L - SX - DX) / punti.length;
  const x = (i: number) => SX + passo * (i + 0.5);
  const y = (v: number) => SU + (H - SU - GIU) * (1 - (v - basso) / (alto - basso));
  const tratti = punti.map((p, i) => (p.valore === null ? "" : `${i > 0 && punti[i - 1]!.valore !== null ? "L" : "M"}${x(i)},${y(p.valore)}`)).join("");
  const ogni = Math.ceil(punti.length / 8);
  return (
    <figure className="grafico">
      <figcaption>{titolo}</figcaption>
      {numeri.length === 0 ? <p>Nessun valore da disegnare: la tabella qui sotto dice perché.</p> : (
        <svg viewBox={`0 0 ${L} ${H}`} role="img" aria-label={`${titolo}. I valori sono nella tabella qui sotto.`}>
          {y0.map((v) => (
            <g key={v}><line className={v === 0 ? "asse" : "griglia"} x1={SX} x2={L - DX} y1={y(v)} y2={y(v)} /><text x={SX - 8} y={y(v)} dy="0.35em" textAnchor="end">{scrivi(v)}</text></g>
          ))}
          <path className="linea" d={tratti} />
          {punti.map((p, i) => (
            <g key={p.nome}>
              {i % ogni === 0 && <text x={x(i)} y={H - 8} textAnchor="middle">{p.breve}</text>}
              {p.valore !== null && <circle className={p.aperto ? "punto punto-aperto" : "punto"} cx={x(i)} cy={y(p.valore)} r="4.5" />}
              <rect className="presa" x={SX + passo * i} y={SU} width={passo} height={H - SU - GIU}><title>{`${p.nome}: ${p.testo}`}</title></rect>
            </g>
          ))}
        </svg>
      )}
      {punti.some((p) => p.valore !== null && p.aperto) && <p className="aiuto">Cerchio vuoto: il periodo non è ancora finito, o il dato è parziale.</p>}
    </figure>
  );
}
