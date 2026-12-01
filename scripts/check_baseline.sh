#!/usr/bin/env bash
# Verifica integrità della baseline 1.1 (BOOT-01). Sola lettura. Exit != 0 se un file diverge.
set -euo pipefail
cd "$(dirname "$0")/../docs/baseline-1.1"
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum --quiet -c SHA256SUMS.txt
else
  shasum -a 256 --quiet -c SHA256SUMS.txt
fi
echo "baseline 1.1: integrità OK"
