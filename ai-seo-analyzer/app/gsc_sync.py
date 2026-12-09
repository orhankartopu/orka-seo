"""Dalga 2: GSC veri cekme (launchd/cron icin). `cd ai-seo-analyzer && .venv/bin/python -m app.gsc_sync`
Son ~7 gunu ceker ve GSC_API olarak upsert eder (idempotent). Ilk kurulumdan sonra calisir."""
from __future__ import annotations

import json
import sys

from . import gsc_api


def main() -> None:
    days = 7
    if len(sys.argv) > 1:
        try:
            days = max(1, int(sys.argv[1]))
        except ValueError:
            pass
    print(json.dumps(gsc_api.sync(days=days), ensure_ascii=False))


if __name__ == "__main__":
    main()
