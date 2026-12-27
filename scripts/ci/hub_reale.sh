#!/usr/bin/env bash
# Prove dell'hub in Chromium contro il server VERO: parte da una demo nuova (scripts/demo.sh), lancia
# frontend/playwright.reale.config.ts e alla fine cancella la demo che ha creato. Le immagini hcm-backend:demo e
# hcm-hub-demo:demo gia presenti si riusano con HCM_DEMO_SENZA_COSTRUIRE=1. Serve `npm ci` in frontend/ e un Chromium.
# Per non cancellare una demo esistente si ferma se la trova.
set -euo pipefail
cd "$(dirname "$0")/../.."
STATO=infrastructure/demo/.stato
if [ -f "$STATO/demo.env" ] || docker volume inspect hcm-demo_pgdata >/dev/null 2>&1; then
  echo "Esiste gia una demo: cancellala con 'bash scripts/demo.sh azzera' prima di lanciare le prove."; exit 1
fi
fine() {
  esito=$?
  [ "$esito" -eq 0 ] || docker logs --tail 40 hcm-demo-api-1 2>&1 || true
  bash scripts/demo.sh azzera --si >/dev/null 2>&1 || true
}
trap fine EXIT
bash scripts/demo.sh avvia | grep -v 'Password'
HCM_E2E_PASSWORD="$(grep '^HCM_DEMO_PASSWORD=' "$STATO/accessi" | cut -d= -f2-)"
HCM_E2E_TOTP="$(grep '^HCM_DEMO_TOTP=' "$STATO/accessi" | cut -d= -f2-)"
export HCM_E2E_PASSWORD HCM_E2E_TOTP
if [ "${GITHUB_ACTIONS:-}" = "true" ]; then echo "::add-mask::$HCM_E2E_PASSWORD"; echo "::add-mask::$HCM_E2E_TOTP"; fi
# Le visite per le prove dell'operatore: subito, così intanto si avvicina la partenza. La sera non si possono creare
# (finirebbero dopo mezzanotte): quelle prove risultano saltate.
visite_app() {
  local testo; testo="$(bash scripts/demo.sh "$1")"
  printf '%s\n' "$testo" >&2
  printf '%s\n' "$testo" | sed -n "s/^Nell'app entra come: //p"
}
ORA="$((10#$(TZ=Europe/Rome date +%H)))"
if [ "$ORA" -lt 22 ]; then
  HCM_E2E_OPERATORE="$(visite_app giro)"; [ -n "$HCM_E2E_OPERATORE" ]; export HCM_E2E_OPERATORE
fi
if [ "$ORA" -lt 19 ]; then
  HCM_E2E_PASSAGGIO="$(visite_app passaggio)"; [ -n "$HCM_E2E_PASSAGGIO" ]; export HCM_E2E_PASSAGGIO
fi
cd frontend
npx playwright test --config playwright.reale.config.ts --trace off "$@"
