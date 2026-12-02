#!/usr/bin/env bash
# Node.js fissato con verifica SHA-256 per la CI dell'hub web (W-ARC-003), come trivy e osv-scanner.
# Uso: source scripts/ci/installa_node.sh   (aggiunge node e npm al PATH, e a GITHUB_PATH se presente)
set -euo pipefail
NODE_VERSION="22.23.5"   # LTS, pubblicata il 2026-11-11
NODE_SHA256="cdeb8670a0c81f51b4dc4ac61919f9b1ad917b304bf8221eb939570663d240f8"
dest="${RUNNER_TEMP:-/tmp}/node-v${NODE_VERSION}"
if [ ! -x "$dest/bin/node" ]; then
  archivio="${RUNNER_TEMP:-/tmp}/node.tar.xz"
  curl -fsSL --proto '=https' -o "$archivio" \
    "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz"
  echo "${NODE_SHA256}  ${archivio}" | sha256sum -c --quiet -
  mkdir -p "$dest" && tar -xJf "$archivio" -C "$dest" --strip-components=1
fi
export PATH="$dest/bin:$PATH"
[ -n "${GITHUB_PATH:-}" ] && echo "$dest/bin" >> "$GITHUB_PATH"
node --version
