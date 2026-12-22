"""Dalga 2: GSC OAuth bir-kerelik yetkilendirme. `cd ai-seo-analyzer && .venv/bin/python -m app.gsc_auth`
Tarayici acilir; Google hesabinla bir kez onayla. Token ~/.oracle/gsc_token.json'a yazilir.
Baglantiyi kesmek icin: `.venv/bin/python -m app.gsc_auth --disconnect`."""
from __future__ import annotations

import sys

from . import gsc_api


def main() -> None:
    if "--disconnect" in sys.argv:
        print("OK:", gsc_api.disconnect())
        return
    print("GSC OAuth: tarayici acilacak, Google hesabinla onayla…")
    res = gsc_api.authorize()
    print("OK:", res)


if __name__ == "__main__":
    main()
