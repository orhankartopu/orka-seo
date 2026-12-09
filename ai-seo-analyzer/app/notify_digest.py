"""Dalga 2: gunluk dijest gonderici (launchd/cron icin).

Kullanim:  cd ai-seo-analyzer && .venv/bin/python -m app.notify_digest
Kanal yapilandirilmazsa hicbir sey gondermez (guvenli no-op)."""
from __future__ import annotations

import json

from .modules import notify


def main() -> None:
    print(json.dumps(notify.send_digest(), ensure_ascii=False))


if __name__ == "__main__":
    main()
