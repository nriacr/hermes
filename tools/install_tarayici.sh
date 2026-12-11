#!/usr/bin/env sh
# Hermes Tarayıcı eklentisini (yerel eklenti local_hermes_browser) yayımlanmış main'den kurar/günceller.
# Ortak mantık Alfred'dedir: tools/app_install.sh (yedek, kilit, test, sürüm doğrulaması). Seçenek: --dry-run.
set -eu
REPO_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
ALFRED_DIR="${ALFRED_DIR:-$(CDPATH= cd -- "$REPO_DIR/.." && pwd)}"
HA_APP_SRC=tarayici exec sh "$ALFRED_DIR/tools/app_install.sh" addon "$REPO_DIR" local_hermes_browser hermes_browser "$@"
