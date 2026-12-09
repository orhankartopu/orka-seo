# Mimari

ORKA SEO üç servis artı bir mobil istemciden oluşur; hepsi tek bir yerel model çalışma zamanıyla konuşur. Bu belge,
neyin **yük taşıyan** neyin **deneysel** olduğu konusunda bilinçli olarak dürüsttür — ne okuyan ne de operatör, ham
dosya/tablo sayısına bakıp yanılsın diye.

## Sistem haritası

```
Flutter mobil ──┐
                ├─▶ ai-seo-analyzer  (FastAPI :8100)  ──┐
web paneli /ui ─┘       SEO · GEO · GSC · fırsatlar      │
                                                         ├─▶ Ollama (yerel)
local-ai-control-center (FastAPI :8000) ─────────────────┘    qwen3:4b  +  bge-m3
       RAG · ajanlar · bilgi tabanı
```

- **Çıkarım çalışma zamanı:** Ollama, yalnızca yerel. Üretim/JSON/RAG için `qwen3:4b-instruct-2507`; gömmeler için `bge-m3`. Çalışma zamanının hiçbir yerinde dış yapay zekâ API'si yok.
- **Depolama:** Servis başına SQLite (WAL modu, `busy_timeout`). Gerçek marka verisi `data/*.db` içinde yaşar ve `.gitignore`dadır.
- **Kimlik köprüsü:** `shared/`, hem web panelinin hem de Flutter istemcisinin kullandığı API sözleşmesini tutar.

## Bileşenler

| Yol | Yığın | Durum |
|---|---|---|
| `ai-seo-analyzer/` | FastAPI · SQLite · httpx | **Çekirdek.** SEO/GEO motoru + cam web paneli. |
| `local-ai-control-center/` | FastAPI · SQLite · Ollama | **Çekirdek.** RAG bilgi tabanı + ajan/model orkestrasyonu. |
| `mobile/` | Flutter | **Çekirdek.** Mobil komuta merkezi (5 aktif ekran). |
| `ops/` | launchd · shell | **Çekirdek.** Otomatik başlatma, watchdog, yedekleme, zamanlanmış özet. |

## Boyut üzerine dürüst not

`ai-seo-analyzer` backend'inde **~92 modül dosyası** ve büyük bir `main.py` var; SQLite şeması **~136 tablo** tanımlıyor.
Bu sayı, 136 yük taşıyan özelliği değil, **aşamalı ve keşifçi geliştirmeyi** yansıtır. İki katmanda oku:

### Yük taşıyan (görünen ürünün üstünde çalıştığı)
`opportunities`, `opportunity_v2`, `content`, `content_quality`, `content_performance`, `content_studio`,
`competitor`, `diagnostics`, `monitoring`, `recovery`, `review`, `kpi`, `experiments`, `unified_search`,
`data_quality`, `pipeline`, `model_router`, `scheduler`, `notifications` — artı GEO paketi
(`ai_crawler_audit`, `ai_referral`, `geo_content_score`, `geo_benchmark`) ve veri bağlayıcıları
(`gsc_*`, `ga4_*`, `importer`). Bunlar ekran görüntülerinde gördüğün sayfaları besler ve test paketi kapsamındadır.

### Deneysel / araştırma (tutuluyor ama ürünün bel kemiği değil)
`cognitive`, `evolution`, `autonomy`, `behavioral`, `experience`, `debate_engine`, `strategic_brain`,
`proactive_intel`, `conversation_engine`, `intelligence_core` ve benzeri "biliş" modülleri daha önceki araştırma
yönleridir. Bazıları bağlı ama ince; birkaçı, özellik olgunlaşana dek bilinçli olarak boş tutulan tabloları besler.

> **Neden tutuluyor?** Projenin gittiği yönü belgeliyorlar. Ama modül ve tablo sayısının büyük görünmesinin *nedeni*
> bunlar ve birleştirme için ilk adaylar. Bitmiş yüzey alanı değil, bir yol haritası olarak gör.

## Mobil

`mobile/lib/main.dart` **5 aktif ekranı** bağlar — Overview, Growth, Intelligence Hub, Operations, Opportunities
Explorer — bunlar uygulamanın sekmeleridir. `screens/` klasöründe toplam ~36 `.dart` dosyası var; geri kalanlar artık
yönlendirilmeyen **eski iterasyonlardır**. Zararsızdırlar (referans verilmiyor) ama temizlik adaylarıdır.

## Bilinen temizlik yol haritası (bilinçli olarak henüz yapılmadı)

Bunlar gerçek ama **riskli** refactor'lar; bir vitrin öncesi aceleye getirilmek yerine takip işi olarak bırakıldı:

1. **`main.py`'ı böl** (şu an ~3.6k satır) — alana göre FastAPI router'larına. Yüksek değer, 714 testlik pakete karşı yüksek regresyon riski — her adımda paket yeşilken yap.
2. **Deneysel modülleri birleştir** — bir `experimental/` paketine, çekirdek yüzey temiz okunsun diye.
3. **Referanssız mobil ekranları kaldır** (~31 eski `.dart` dosyası) — hiçbirinin dolaylı import edilmediği doğrulandıktan sonra.
4. **Boş tabloları buda** — eşleşen deneysel özellikler bitince ya da düşünce şemadan.

Her biri, çalışan ve test edilmiş sistem kozmetik bir kazanç için istikrarsızlaşmasın diye bilinçli olarak ertelendi.
