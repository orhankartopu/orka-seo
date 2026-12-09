"""Dalga 2: GSC OAuth bir-kerelik yetkilendirme. `cd ai-seo-analyzer && .venv/bin/python -m app.gsc_auth`
Tarayici acilir; Google hesabinla bir kez onayla. Token ~/.oracle/gsc_token.json'a yazilir."""
from __future__ import annotations

from . import gsc_api


def main() -> None:
    print("GSC OAuth: tarayici acilacak, Google hesabinla onayla…")
    res = gsc_api.authorize()
    print("OK:", res)


if __name__ == "__main__":
    main()
