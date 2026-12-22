"""Dalga 4: GA4 OAuth bir-kerelik yetkilendirme + hizli test.
  cd ai-seo-analyzer && .venv/bin/python -m app.ga4_auth          # OAuth onayi
  cd ai-seo-analyzer && .venv/bin/python -m app.ga4_auth --test    # AI-referral ceker"""
from __future__ import annotations

import json
import sys

from . import ga4_api


def main() -> None:
    if "--disconnect" in sys.argv:
        print("OK:", ga4_api.disconnect())
        return
    if "--test" in sys.argv:
        print(json.dumps(ga4_api.fetch_ai_referrals(), ensure_ascii=False, default=str))
        return
    print("GA4 OAuth: tarayici acilacak, Google hesabinla onayla (analytics.readonly)…")
    print("OK:", ga4_api.authorize())


if __name__ == "__main__":
    main()
