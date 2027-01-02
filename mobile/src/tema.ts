/** Token visivi dell'app, approvati dal titolare il 2027-01-02 (DEC-220): si cambiano solo qui. Gli stessi colori stanno in frontend/src/stile/token.css. */
export const colori = {
  sfondo: "#ffffff",
  testo: "#17211f",
  accento: "#125e66",
  sulAccento: "#ffffff",
  errore: "#8f1d1d",
  attenzione: "#694600",
  /** Contorni e separatori: 3:1 sul bianco. */
  bordo: "#66736f",
} as const;

/** Nome del carattere incluso nell'app (app.json, packages/caratteri). */
export const carattere = "Atkinson Hyperlegible Next";
export const spazio = { s: 8, m: 16, l: 24 } as const;
export const raggio = 8;
export const bersaglioMinimo = 48;
export const testoBase = 16;
