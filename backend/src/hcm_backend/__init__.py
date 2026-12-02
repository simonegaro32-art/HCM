"""HomeCare Management 2.0 - backend: monolite modulare (API) e worker (HCM-05 ARC-DES-001)."""

from importlib import metadata

try:
    __version__ = metadata.version("hcm-backend")
except metadata.PackageNotFoundError:  # sorgente non installato
    __version__ = "0.0.0"
