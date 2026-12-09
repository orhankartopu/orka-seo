"""Reliability & Recovery: servis yeniden baslatildiginda yarim kalan isleri toparlar.

Arka plan gorevleri (workflow, crawl) process olunce kaybolur; bu modul restart'ta
'running' kalan kayitlari tespit edip kontrollu olarak isaretler.
"""

from __future__ import annotations

from .. import db
from . import activity, notifications


def recover_on_startup() -> dict:
    conn = db.connect()
    recovered = {"workflows": 0, "crawls": 0}
    try:
        # Yarida kalan workflow'lar -> error (yeniden calistirilabilir)
        cur = conn.execute(
            "UPDATE agent_workflows SET status='error', result=COALESCE(result,'Servis yeniden başlatıldı; iş yarıda kaldı.') "
            "WHERE status='running'")
        recovered["workflows"] = cur.rowcount
        # Yarida kalan crawl'lar -> paused (devam ettirilebilir)
        cur2 = conn.execute("UPDATE crawl_jobs SET status='paused' WHERE status='running'")
        recovered["crawls"] = cur2.rowcount
        conn.commit()
    finally:
        conn.close()
    if recovered["workflows"] or recovered["crawls"]:
        activity.log("system", "recovery",
                     f"Restart kurtarma: {recovered['workflows']} workflow, {recovered['crawls']} crawl", "done")
        notifications.notify("critical", "Servis yeniden başlatıldı",
                             f"{recovered['workflows']} workflow ve {recovered['crawls']} crawl yarıda kalmıştı; işaretlendi.",
                             priority="high", category="system")
    return recovered
