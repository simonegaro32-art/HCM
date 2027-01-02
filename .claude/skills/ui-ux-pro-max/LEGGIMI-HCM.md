# ui-ux-pro-max in HCM (DEC-61)

Copia di `.claude/skills/ui-ux-pro-max` da https://github.com/nextlevelbuilder/ui-ux-pro-max-skill
(Next Level Builder, MIT, commit dcb7d30481a199b2c34d8b55316a2e5b44c6fcc7). `references/`, `data/` e gli script di
ricerca sono copiati senza modifiche; in SKILL.md è aggiunto solo il riquadro «HCM (DEC-61)» sotto il titolo. Tolti: `scripts/tests/`, `scripts/validate_data.py`
(manutenzione dei dati dell'autore) e i file dati che servono solo a quello (`google-font-licenses.json`,
`phosphor-icons-upstream.json`, `data-provenance.json`). Le altre skill del pacchetto (design, brand, banner,
slides, ui-styling, design-system) e la CLI non sono state copiate.

Regole per HCM:

- **Prevale `hcm-design`**, e sopra di essa REQ, DEC e HCM-09 §2. Questa skill è un archivio di consigli da
  consultare, non una fonte di decisioni.
- Usare soprattutto `--domain ux` (accessibilità, moduli, tocco), `--stack react-native` (app) e `--stack react`
  (hub), `--domain chart` per i grafici. Script solo Python standard, nessuna rete: `python3 -I <percorso>/scripts/search.py "<query>" --domain ux`.
- **`--design-system` solo nella fase Design (DEC-219) e solo per cercare idee**: propone anche pattern da landing page e
  stili (per esempio glassmorphism, neumorphism) vietati da `hcm-design` §2, che si scartano. Stile, palette e font li sceglie
  il titolare fra proposte che ha visto. Fuori da quella fase non si usa.
- **Mai `--persist`, `--preview`, `--tokens` su file, `--force`**: i token stanno in un solo file per piattaforma
  (`hcm-design` §3) e l'anteprima HTML carica font da Google (vietato: font solo nel pacchetto).
- Nessun dato di progetto o personale nelle query.
- Il checklist "Pre-Delivery" di `references/pro-rules.md` si può usare in `hcm-verify` accanto a quello di
  `hcm-design` §7; gli esiti non provati restano NOT_RUN.
