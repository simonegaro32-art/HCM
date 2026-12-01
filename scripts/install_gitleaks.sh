#!/usr/bin/env bash
# Scarica Gitleaks alla versione fissata e ne verifica lo SHA-256 prima di usarlo.
# Installa in .tools/bin (ignorato da Git). Usato da CI e dal pre-commit locale.
set -euo pipefail
VERSION="8.30.1"
declare -A SHA=(
  [linux_x64]="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
)
case "$(uname -s)_$(uname -m)" in
  Linux_x86_64) PLATFORM=linux_x64 ;;
  *) echo "Piattaforma $(uname -s)_$(uname -m) senza checksum registrato: aggiungilo a project/tools-register.yaml" >&2; exit 3 ;;
esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/.tools/bin"
mkdir -p "$DEST"
if [[ -x "$DEST/gitleaks" ]] && "$DEST/gitleaks" version 2>/dev/null | grep -q "$VERSION"; then
  echo "$DEST/gitleaks"; exit 0
fi
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
ARCHIVE="gitleaks_${VERSION}_${PLATFORM}.tar.gz"
curl -fsSL --proto '=https' -o "$TMP/$ARCHIVE" "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/${ARCHIVE}"
echo "${SHA[$PLATFORM]}  $TMP/$ARCHIVE" | sha256sum -c --quiet -
tar -xzf "$TMP/$ARCHIVE" -C "$TMP" gitleaks
install -m 0755 "$TMP/gitleaks" "$DEST/gitleaks"
echo "$DEST/gitleaks"
