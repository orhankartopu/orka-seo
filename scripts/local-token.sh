#!/usr/bin/env bash
# Yerel anahtari EKRANA YAZMADAN panoya kopyalar (web paneli girisi icin).
set -euo pipefail
f="$(cd "$(dirname "$0")/.." && pwd)/shared/.local_token"
[ -f "$f" ] || { echo "Anahtar henuz yok: once servisi baslatip http://127.0.0.1:8100/ui acin." >&2; exit 1; }
pbcopy < "$f"
echo "Yerel anahtar panoya kopyalandi."
