# Verbale BOOT-04/05/09 (passi 3–5 del piano snellito)

Data: 2026-12-02. Esecutore: sessione cloud Claude Code, su autorizzazione del titolare a lavorare in autonomia.
Nessun PASS fittizio: ogni esito sotto è stato osservato, oppure è dichiarato NOT_RUN.

## Contesto e decisioni applicate
- Piano snellito in 6 passi approvato dal titolare; ambiente agenti = sessioni cloud Claude Code.
- Piano GitHub Free: la branch protection su repo privato non è applicata. Regola compensativa: nessuna PR si
  unisce con il check `ci-ok` rosso; merge solo del titolare. Il gate H0 dovrà registrarlo come residuo accettato o risolto.
- Nessun segreto: la CI usa un PostgreSQL effimero con autenticazione `trust` e nessuna password.

## Cosa è stato creato
| Area | File | Riferimento |
|---|---|---|
| CI | `.github/workflows/ci.yml` (job baseline-integrity, harness-tests, rls-postgres, gitleaks, dependency-audit, ci-ok) | HCM-16 §16.14 CI-01/02/04/09/12 |
| Test RLS | `tests/rls/` fixture sintetica, 17 prove positive e negative con ruolo `hcm_app` reale | DAT-019, SEC-POL-005 |
| Istruzioni | `AGENTS.md`, `CLAUDE.md` (`@AGENTS.md`) | §16.8 |
| Subagent | `domain-architect` (sola lettura), `backend-data` (worktree) | §16.3 |
| Skill | `hcm-plan`, `hcm-verify`, `hcm-handoff` | §16.5 (ridotte) |
| Hook | HK-01 SessionStart, HK-02 PreToolUse, HK-04 pre-commit Git | §16.7 |
| Script | `scripts/hcm_find_id.py`, `check_baseline.sh`, `install_gitleaks.sh` | §16.7.1 |
| Registro | `project/tools-register.yaml` (solo pyright-lsp ammesso) | §16.12 |

## Esiti locali (container cloud, PostgreSQL 16.15, Python 3.13)
| Controllo | Esito | Evidenza |
|---|---|---|
| Integrità baseline | PASS | `scripts/check_baseline.sh` → OK, 19 file |
| Test harness (hook, script ID) | PASS | `pytest tests/harness` → 55 passed |
| Test RLS su fixture corretta | PASS | `pytest tests/rls` → 17 passed |
| Difetto: nuova tabella tenant senza RLS | Bloccato | 1 failed (inventario) |
| Difetto: policy `USING (true)` | Bloccato | 7 failed (inventario + letture cross-tenant) |
| Difetto: manca `FORCE ROW LEVEL SECURITY` | Bloccato | 1 failed (inventario) |
| Difetto: ruolo applicativo con `BYPASSRLS` | Bloccato | 6 failed (attributi ruolo + letture) |
| Gitleaks 8.30.1 sul working tree | PASS | nessun segreto |
| Gitleaks pre-commit su segreto sintetico | Bloccato | vedi sotto, §Prove pre-commit |
| pip-audit 2.10.1 su requirements-dev | PASS | nessuna vulnerabilità nota |
| OSV-Scanner 2.7.1 | NOT_RUN | api.osv.dev non raggiungibile dal container; gira in CI |

Il Python della CI è 3.12; il locale era 3.13. Gli esiti della CI vanno registrati separatamente.

## Da completare (NOT_RUN)
1. Esecuzione della CI su GitHub per la PR di bootstrap (attesa: verde).
2. Prova a secco in CI: PR `boot/dryrun-rls-defect` con tabella tenant senza RLS (attesa: `rls-postgres` e `ci-ok` rossi). Dopo l'osservazione la PR si chiude senza unire.
3. Caricamento effettivo in una sessione Claude Code aperta sul repo: hook HK-01/HK-02 attivi, subagent e skill visibili, plugin pyright-lsp caricato. Rientra nello smoke test del passo 6.
4. Fissare il digest dell'immagine `postgres:16`.

## Limiti noti
- HK-02 è feedback, non isolamento: il confine vero è il container cloud, la CI e la review del titolare.
- La fixture RLS dimostra il meccanismo, non il modello dati HCM-07 (che arriva in M02/M03).
- Il pre-commit Gitleaks usa un binario con checksum registrato solo per Linux x86_64.
