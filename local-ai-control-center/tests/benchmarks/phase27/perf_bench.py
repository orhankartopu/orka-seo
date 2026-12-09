"""Phase 27 (C) — performans benchmark (M3 16GB, REAL Ollama).

Ölçer: embedding/retrieval/synthesis latency (cold+warm), eşzamanlılık 1/5/10, P50/P95,
timeout/hata oranı (varsayılan 120s SLA'ya göre), eşzamanlılık kaynaklı ek gecikme (kuyruk etkisi),
ölçüm sırasında boş RAM. Servisler KAPALI (model kaynağını servis yükünden ayırmak için);
servis açıkken çakışmanın daha kötü olduğu ayrıca raporlanır.

Çalıştırma:
  LACC_TIMEOUT=300 LACC_DB=/tmp/claude-501/p27_perf.db .venv/bin/python tests/benchmarks/phase27/perf_bench.py
"""
from __future__ import annotations
import asyncio, json, pathlib, statistics, subprocess, sys, time
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_v2 import build

SLA = 120.0  # varsayılan client timeout; bunu aşan çağrı "timeout (default SLA)" sayılır


def free_ram_gb():
    try:
        out = subprocess.check_output(["vm_stat"], text=True)
        free = inactive = 0
        for ln in out.splitlines():
            if "Pages free" in ln: free = int(ln.split(":")[1].strip().rstrip("."))
            if "Pages inactive" in ln: inactive = int(ln.split(":")[1].strip().rstrip("."))
        return round((free + inactive) * 4096 / 1073741824, 2)
    except Exception:
        return None


def pct(xs, p):
    if not xs: return None
    s = sorted(xs); return round(s[min(len(s) - 1, int(len(s) * p))], 2)


async def main():
    from app import db, rag
    db.init_db()
    corpus, qs = build()
    for did, d in corpus.items():
        await rag.ingest(d["name"], d["kind"], d["text"], category=d["meta"], source="perf")
    probes = [q["question"] for q in qs if q["category"] in ("1_simple", "6_technical", "8_conflict")][:12]
    R = {"meta": {"real": True, "model": "qwen2.5:3b", "embed": rag.EMBED_MODEL, "sla_s": SLA,
                  "services": "down", "ts": time.strftime("%Y-%m-%d %H:%M")}}

    # ---- embedding latency (warm) ----
    emb = []
    for _ in range(20):
        t = time.time(); await rag._client.embed("örnek sorgu metni", rag.EMBED_MODEL); emb.append(time.time() - t)
    R["embedding_ms"] = {"p50": round(statistics.median(emb) * 1000), "p95": round(pct(emb, 0.95) * 1000),
                         "mean": round(statistics.mean(emb) * 1000)}
    # ---- retrieval latency (embed + scan, LLM yok) ----
    ret = []
    for q in probes:
        t = time.time(); await rag.search(q, k=5); ret.append(time.time() - t)
    R["retrieval_ms"] = {"p50": round(statistics.median(ret) * 1000), "p95": round(pct(ret, 0.95) * 1000)}

    # ---- synthesis cold-start: qwen'i boşalt, ilk ask() ----
    subprocess.run(["curl", "-s", "http://localhost:11434/api/generate", "-d",
                    '{"model":"qwen2.5:3b","prompt":"x","stream":false,"keep_alive":0}'],
                   capture_output=True, timeout=130)
    await asyncio.sleep(3)
    t = time.time()
    try:
        await rag.ask(probes[0], k=5); cold = round(time.time() - t, 2)
    except Exception as e:
        cold = f"FAIL>{round(time.time()-t,1)}s:{type(e).__name__}"
    R["synthesis_cold_start_s"] = cold

    # ---- concurrency 1/5/10 (full ask) ----
    async def timed_ask(q):
        t = time.time()
        try:
            await rag.ask(q, k=5); return (time.time() - t, None)
        except Exception as e:
            return (time.time() - t, type(e).__name__)

    conc_res = {}
    for c in (1, 5, 10):
        wave = (probes * ((c // len(probes)) + 1))[:c]
        ram_before = free_ram_gb()
        t0 = time.time()
        results = await asyncio.gather(*[timed_ask(q) for q in wave])
        wall = time.time() - t0
        ram_during = free_ram_gb()
        lats = [r[0] for r in results]; errs = [r[1] for r in results if r[1]]
        timeouts = sum(1 for l in lats if l >= SLA)
        conc_res[f"c{c}"] = {"n": c, "wall_s": round(wall, 1),
                             "latency_p50_s": pct(lats, 0.5), "latency_p95_s": pct(lats, 0.95),
                             "latency_max_s": round(max(lats), 1), "latency_mean_s": round(statistics.mean(lats), 1),
                             "errors": len(errs), "error_types": list(set(errs)),
                             "timeouts_ge_sla": timeouts, "free_ram_gb_before": ram_before,
                             "free_ram_gb_during": ram_during}
    R["concurrency"] = conc_res
    # kuyruk etkisi: conc10 mean - conc1 mean
    try:
        R["queue_overhead_s_c10_vs_c1"] = round(conc_res["c10"]["latency_mean_s"] - conc_res["c1"]["latency_mean_s"], 1)
    except Exception:
        R["queue_overhead_s_c10_vs_c1"] = None

    (HERE / "results_v2_perf.json").write_text(json.dumps(R, ensure_ascii=False, indent=2))
    print("=== PHASE27 (C) PERFORMANS (REAL, M3 16GB, servisler kapalı) ===")
    print(f"  embedding_ms {R['embedding_ms']}")
    print(f"  retrieval_ms {R['retrieval_ms']}")
    print(f"  synthesis_cold_start_s {R['synthesis_cold_start_s']}")
    for c, v in conc_res.items():
        print(f"  {c}: p50={v['latency_p50_s']}s p95={v['latency_p95_s']}s max={v['latency_max_s']}s "
              f"err={v['errors']} timeout>=120s={v['timeouts_ge_sla']} ram_free={v['free_ram_gb_during']}GB wall={v['wall_s']}s")
    print(f"  queue_overhead c10-c1 mean: {R['queue_overhead_s_c10_vs_c1']}s")


if __name__ == "__main__":
    asyncio.run(main())
