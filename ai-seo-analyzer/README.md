# AI SEO Analyzer

Bağımsız, yerel SEO analiz servisi. CSV tabanlı veri modeli; analizler yerel Ollama modeliyle. İlk hedef: **orhankartopu.com**. Dış/bulut AI yok. **Gerçek SEO verisi yalnızca yerel SQLite'ta tutulur; dışarı veya Claude Code'a gönderilmez.**

## Kurulum ve çalıştırma

```bash
cd ai-seo-analyzer
uv sync
./run.sh                 # http://127.0.0.1:8100  (arayüz: /ui)
```

## Kullanım

1. Search Console / Analytics CSV dışa aktarımını `data/raw/` klasörüne koy.
2. Arayüzden (`/ui`) ya da API'den içe aktar:

```bash
curl -s -H "Content-Type: application/json" -X POST http://127.0.0.1:8100/import/search-console \
  --data '{"filename":"queries.csv"}'
```

CSV başlıkları Türkçe/İngilizce ve farklı formatlarda olabilir; içe aktarıcı toleranslı eşler (Sorgu/Query, Tıklamalar/Clicks, TO/CTR, Pozisyon/Position …).

## Endpoint'ler

| Yöntem | Yol | Açıklama |
|--------|-----|----------|
| GET | `/health` | Durum + satır sayıları |
| POST | `/import/search-console` | Search Console CSV içe aktar |
| POST | `/import/analytics` | Analytics CSV içe aktar |
| GET | `/dashboard` | SEO Dashboard özeti |
| GET | `/queries/top` | En iyi sorgular (`?order=clicks|impressions|position`) |
| GET | `/queries/opportunities` | Hızlı kazanım fırsatları (8–30 konum, yüksek gösterim) |
| GET | `/insights` | Yerel modelle kısa SEO değerlendirmesi |

## Veri modeli

- `search_console(date, query, page, clicks, impressions, ctr, position)`
- `analytics(date, channel, sessions, users, engagement, avg_duration)`
- `import_log(kind, filename, rows)`

## Modüller — durum

| Modül | Durum |
|-------|-------|
| SEO Dashboard | ✅ |
| Search Performance | ✅ |
| Search Console / Analytics CSV Import | ✅ |
| Keyword Intelligence (top + fırsatlar + eksik konular) | ✅ |
| Content Intelligence (niyet, sorgu-sayfa eşleme, öneri) | ✅ |
| Technical SEO (crawler, sorunlar, kırık bağlantı, duplicate) | ✅ |
| Competitor Analysis (rakip tarama, ortak kelime, boşluk) | ✅ |
| SEO Strategy Engine (önceliklendirme + yerel model) | ✅ |
| Experiment Manager (önce/sonra karşılaştırma) | ✅ |
| Yerel model içgörüsü (/insights, /strategy/insight) | ✅ |

### Yeni endpoint'ler (modüller)
`POST /crawl` · `GET /technical` · `GET /pages` · `GET /pages/detail` · `POST /content/analyze` · `GET /content` · `GET /content/missing` · `POST/GET/DELETE /competitors` · `GET /competitors/compare` · `POST /strategy/build` · `GET /strategy` · `GET /strategy/insight` · `POST/GET /experiments` · `POST /experiments/{id}/evaluate` · `GET /search-performance`

> Crawler yalnızca herkese açık sayfaları çeker; kibar (sayfa sınırı, zaman aşımı, gecikme). Gerçek veri yerelde kalır; yerel modele yalnızca özet gider.

## Test

```bash
uv run pytest -q
```

## Güvenlik

- Servis yalnızca `127.0.0.1`.
- İçe aktarma yalnızca `data/raw/` içindeki `.csv` dosyalarını okur (dizin kaçışı engellenir).
- Gerçek veri yerelde kalır; `/insights` yalnızca **özet** veriyi yerel modele verir, ham veriyi değil.
