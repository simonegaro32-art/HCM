# Consegna del 1 dicembre 2026 (archivio)

Copia **identica** della cartella `00_CONSEGNA` dello zip `HCM_Consegna_Claude_Code` (hash in `SHA256SUMS.txt`).
Sono le istruzioni con cui il progetto è ripartito. **Non sono fonti attive**: valgono la baseline
(`docs/baseline-1.1/`) e le deroghe registrate in [`docs/DECISIONI.md`](../DECISIONI.md). Non modificare questi file.

| File | Stato | Cosa vale oggi |
|---|---|---|
| `00_LEGGIMI.md` | Superato in parte | I passi 2–3 (ambiente isolato sul Mac, CLI nella VM) sono sostituiti dalle sessioni cloud: DEC-01 |
| `01_PROMPT_INIZIALE_CLAUDE.md` | Superato in parte | I principi restano validi (niente PASS fittizi, niente codice prima di H0, RLS in CI, approvazione umana). Ambiente, numero di BOOT, agenti/skill e benchmark: DEC-01…05 |
| `02_STATO_EFFETTIVO_BOOT.md` | Storico | Fotografia al 1/12. ENV-W02 chiuso con macOS 26.7.3; ENV-W01/W03/W04 non rilevanti (il Mac non esegue agenti). Stato attuale: `HANDOFF.md` |
| `03_PIANO_RIPRESA_BOOT.md` | Superato in parte | §1 (prerequisiti Mac, Colima, LPOC) superato da DEC-01; §2 (11 BOOT) da DEC-02; §3 da DEC-05/06; §4 benchmark da DEC-04. §5 (H0 e precedenze) resta valido |
| `04_MODELLI_EVIDENZE.md` | Valido | Modello per i verbali, in forma leggera |
