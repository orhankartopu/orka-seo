<div align="center">

# 🐋 ORKA SEO

### %100 yerel çalışan bir Büyüme İşletim Sistemi — SEO + GEO + Marka Zekâsı, çekirdeğinde bir dürüstlük motoruyla

*Dış/ücretli yapay zekâ API'si yok. Bulut çıkarımı yok. Verin makineden çıkmaz.*

[![Testler](https://img.shields.io/badge/testler-982%20ge%C3%A7iyor-2ecc71)](#-vaat-de%C4%9Fil-test-edilmi%C5%9F)
[![Yerel](https://img.shields.io/badge/%C3%A7%C4%B1kar%C4%B1m-%25100%20yerel%20(Ollama)-6c5ce7)](#-100-yerel)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20SQLite-05998b)](#-mimari)
[![Mobil](https://img.shields.io/badge/mobil-Flutter-02569B)](#-mimari)
[![Lisans](https://img.shields.io/badge/lisans-MIT-black)](LICENSE)

</div>

---

> **Bu ne, dürüstçe söylemek gerekirse.** ORKA SEO tek kişilik bir "büyüme işletim sistemi": tek bir markanın
> SEO/GEO'sunu tek kişi yürütüyor ve analizi ücretli bir API yerine **yerel bir dil modeli** yapıyor. Çok kiracılı bir
> SaaS **değil** ve öyleymiş gibi de davranmıyor. Asıl fikri bir **dürüstlük motoru**: ekranda görünen her sayı,
> nereden geldiğiyle etiketli (`VERIFIED` gerçek veri / `SEEDED` örnek veri, `FACT` / `INFERENCE`). Böylece operatör,
> şık görünen ama aslında uydurma bir panele asla kanmıyor. Uydurma metriklerle dolu bir alanda, bu kaynak disiplini
> işin bütün meselesi.

<div align="center">
<img src="images/overview.jpg" alt="ORKA SEO — cam efektli komuta paneli" width="860">
<br><em>Komuta paneli — gerçek Google Search Console verisi, yerel SEO sağlık skoru, kelime fırsatları.</em>
</div>

---

## ✨ Farkı ne

| | Tipik SEO aracı | **ORKA SEO** |
|---|---|---|
| **Çıkarım** | Ücretli API (OpenAI vb.) | **%100 yerel** (Ollama · `qwen3:4b` + `bge-m3`) |
| **Veri konumu** | Bulut | **Yalnızca senin makinen** — SQLite dosyaları, hiçbir şey dışarı çıkmaz |
| **Dürüstlük** | "Sayıya güven" | **Her metriğe kaynak etiketi** — `VERIFIED`/`SEEDED`, `FACT`/`INFERENCE` |
| **GEO (AI motor görünürlüğü)** | Dil modeliyle tahmin | **Gerçek birinci-taraf sinyaller** — robots.txt denetimi + erişim logu + içerik skoru |
| **Yığın** | Kapalı kutu SaaS | FastAPI + SQLite + Ollama + RAG + Flutter — hepsi okunabilir, hepsi senin |
| **Maliyet** | Aylık abonelik | Ücretli API faturası yok (donanım ve bakım sana ait) |

## 🔭 GEO paketi (Üretken Motor Optimizasyonu)

Arama, Google linklerinden yapay zekâ cevaplarına (ChatGPT, Perplexity, Gemini) kaydıkça asıl soru şu oluyor: "yapay
zekâ motorları bizi görüyor mu?" ORKA SEO bunu **üç dürüst katmanla** yanıtlıyor — uydurma bir "AI görünürlük skoru"
olmadan:

<div align="center">
<img src="images/geo.jpg" alt="GEO görünürlük — AI tarayıcı hazırlığı, gerçek aktivite, içerik skoru" width="860">
</div>

1. **Bizi tarayabiliyorlar mı?** — 14 AI tarayıcısı için canlı `robots.txt` + `llms.txt` denetimi (GPTBot, ClaudeBot, PerplexityBot, …), kritik 6 tanesi üzerinden puanlanır.
2. **Taradılar / yönlendirdiler mi?** — sunucu erişim logundan AI-bot ziyaretlerini ve AI-yönlendirme oturumlarını ayrıştırır (log dosyası olmadan aynı sinyal için opsiyonel GA4 bağlayıcısı).
3. **Alıntılanabilir miyiz?** — fırsat kuyruğunu besleyen, belirlenimci bir GEO içerik skoru (makro yapı / mezo açıklık / mikro sinyaller).

Her katman, tam olarak neyi kanıtladığı ve neyi kanıtlamadığıyla etiketli. Dış motor sıralaması ücretli bir API ister
— ve arayüz bunu uydurmak yerine açıkça söyler.

## 🩺 Operasyon & öz-sağlık

<div align="center">
<img src="images/health.jpg" alt="Sistem sağlığı — 12 kontrol, hepsi yeşil, yerel model doğrulandı" width="860">
</div>

Yerleşik bir sağlık paneli 12+ kontrol çalıştırır (DB bütünlüğü, disk, veri tazeliği, yerel-model erişilebilirliği, API
gecikmesi, servis ulaşılabilirliği). Böylece operatör, sistemin yalnızca sayfayı açtığını değil, gerçekten çalıştığını
her an bilir.

## 🧱 Mimari

```
┌─────────────────┐     ┌──────────────────────┐     ┌─────────────────┐
│  Flutter mobil  │────▶│  ai-seo-analyzer     │     │  local-ai-       │
│  (komuta deki)  │     │  FastAPI  :8100      │     │  control-center  │
└─────────────────┘     │  SQLite · GEO · GSC  │     │  FastAPI  :8000  │
                        └──────────┬───────────┘     │  RAG · ajanlar   │
                                   │                 └────────┬─────────┘
                                   ▼                          ▼
                        ┌──────────────────────────────────────────────┐
                        │  Ollama (yerel)  ·  qwen3:4b  +  bge-m3        │
                        └──────────────────────────────────────────────┘
```

| Bileşen | Yığın | Rol |
|---|---|---|
| **`ai-seo-analyzer`** | FastAPI · SQLite · httpx | SEO/GEO motoru, GSC içe aktarma, fırsat kuyruğu, cam web paneli (`/ui`) |
| **`local-ai-control-center`** | FastAPI · SQLite · Ollama | Yerel RAG bilgi tabanı, ajan motoru, model orkestrasyonu |
| **`mobile`** | Flutter | İki backend üstünde mobil komuta merkezi |
| **`ops`** | launchd · shell | Otomatik başlatma, watchdog, yedekleme |

Daha derin yapı ve hangi modüllerin **çekirdek** hangilerinin **deneysel/araştırma** olduğuna dair dürüst not
[`ARCHITECTURE.md`](ARCHITECTURE.md) içinde.

## 🧪 Test durumu

| Paket | Sonuç (Aralık 2026, macOS) |
|---|---|
| `ai-seo-analyzer` (pytest) | **880 geçti** |
| `local-ai-control-center` (pytest) | **102 geçti, 1 atlandı** (canlı model ister) |
| `mobile` (flutter analyze + test) | **Güncel kodla çalıştırılmadı** |

## 🚀 Hızlı başlangıç

**Gerekenler:** [Ollama](https://ollama.com), Python 3.11+, [uv](https://docs.astral.sh/uv/) ve (mobil için) Flutter.

```bash
# 1) Yerel modelleri indir (tek seferlik)
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull bge-m3

# 2) SEO + GEO motoru
cd ai-seo-analyzer && uv sync && ./run.sh      # → http://127.0.0.1:8100/ui

# 3) Yerel AI Kontrol Merkezi (RAG + ajanlar)
cd local-ai-control-center && uv sync && ./run.sh   # → http://127.0.0.1:8000/ui
```

Sonra komuta paneli için **http://127.0.0.1:8100/ui** aç. İlk girişte yerel anahtar istenir: `./scripts/local-token.sh`
anahtarı panoya kopyalar ([ayrıntı](docs/LOCAL_AUTH.md)). Komut paleti için <kbd>⌘</kbd>+<kbd>K</kbd>.

> İlk çalıştırmada, arayüz hiç boş kalmasın diye açıkça `SEEDED` etiketli örnek satırlar gelir. Kendi Google Search
> Console çıktını getir (ya da GSC/GA4 OAuth bağlayıcılarını bağla) ve bunları `VERIFIED` gerçek veriyle değiştir.

## 🔒 %100 yerel

- **Dış/ücretli yapay zekâ API'si yok, API anahtarı yok.** Tüm çıkarım yerel Ollama modelleriyle çalışır.
- **Verin yerelde kalır.** Diskinde SQLite dosyaları; gerçek marka verisi `.gitignore`da ve asla commit'lenmez.
- **Claude Code yalnızca geliştirme aracı** — sistemi kurar; çalışma zamanında devrede değildir.

## 📂 Kapsam & durum (dürüst)

- **Tasarımı tek-marka.** Tek operatör / tek site için ayarlı; başkalarının olduğu gibi kurduğu bir ürün değil, kişisel bir Büyüme İşletim Sistemi.
- **Türkçe öncelikli arayüz.** Türkçe bir SEO pratiği için yapıldı; motor mantığı dilden bağımsız.
- **Bazı modüller araştırma/deneysel.** Sistem aşamalar hâlinde büyüdü; `ARCHITECTURE.md` neyin yük taşıyan neyin keşif amaçlı olduğunu işaretler, modül sayısı seni yanıltmasın.

## 🔐 Güvenlik

Yerel kullanım için tasarlandı; **internete açmayın**. Ayrıntı: [SECURITY.md](SECURITY.md).

## 📜 Lisans

[MIT](LICENSE) © 2026 Orhan Kartopu

<div align="center"><sub>Yerel kuruldu. Dürüstçe ölçüldü.</sub></div>
