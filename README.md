# HCM — HomeCare Management 2.0 (laboratorio di bootstrap)

Repository privato del progetto ripartito sulla **baseline 1.1** (`docs/baseline-1.1/`).
Fase attuale: **M01**. Gate H0 firmato dal titolare il 2026-12-02 ([verbale](docs/boot/H0_Verbale_Firma.md)). Nessuna pubblicazione senza il titolare.

Questo repository è l'**unica fonte** del progetto: quello che non è qui non vale.

| Domanda | Dove |
|---|---|
| Cosa deve fare il software? | [`docs/baseline-1.1/`](docs/baseline-1.1/) — immutabile (HCM-02 requisiti, HCM-12 precedenze, HCM-13 tracciabilità, HCM-15 milestone, HCM-16 harness) |
| Cosa abbiamo deciso di diverso dalla baseline? | [`docs/DECISIONI.md`](docs/DECISIONI.md) |
| A che punto siamo, cosa si fa adesso? | [`HANDOFF.md`](HANDOFF.md) |
| Cosa è stato provato e con che esito? | [`docs/boot/`](docs/boot/) (mappa dei passi in [`docs/boot/README.md`](docs/boot/README.md)) |
| Istruzioni per gli agenti | [`AGENTS.md`](AGENTS.md), importato da [`CLAUDE.md`](CLAUDE.md) |
| Strumenti ammessi | [`project/tools-register.yaml`](project/tools-register.yaml) |
| Istruzioni di consegna originali (archivio, in parte superate) | [`docs/consegna/`](docs/consegna/) |

Regola di merge (piano GitHub Free, senza branch protection): **nessuna PR si unisce con la CI rossa**. L'agente principale può unire con `scripts/hcm_merge_pr.py` le PR verdi che non toccano file di governance; le altre e la pubblicazione finale restano del titolare (DEC-14).
