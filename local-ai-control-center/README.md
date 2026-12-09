# Local AI Control Center

Yerel AI platformu: sohbet, konuşma hafızası, modüler ajan motoru, araç sistemi, görev ve model yönetimi, web yönetim arayüzü. Dış/bulut AI yok; her şey `127.0.0.1` üzerinde, yerel Ollama ile.

## Gereksinimler

- macOS (Apple Silicon), Homebrew, Python 3.12+, uv
- Ollama + bir model (başlangıç: `qwen2.5:3b`)

```bash
brew services start ollama
ollama pull qwen2.5:3b
```

## Kurulum ve çalıştırma

```bash
cd local-ai-control-center
uv sync
./run.sh                 # http://127.0.0.1:8000
```

- Web yönetim arayüzü: **http://127.0.0.1:8000/ui**
- API dokümanı: http://127.0.0.1:8000/docs

## Yönetim arayüzü (9 ekran)

Dashboard · AI Chat · Conversations · Agents · Tools · Models · Tasks · Execution History · Settings.

## API özeti

| Yöntem | Yol | Açıklama |
|--------|-----|----------|
| GET | `/health` | Ollama + model durumu |
| POST | `/chat` | Sohbet (konuşma id'si ile hafıza/bağlam) |
| POST | `/agent` | Ajana görev ver (araç seçip çalıştırır) |
| GET/POST | `/conversations` | Konuşmaları listele/oluştur |
| GET/PATCH/DELETE | `/conversations/{id}` | Getir / yeniden adlandır / sil |
| GET | `/conversations/{id}/messages` | Konuşma mesajları |
| GET | `/tools` · POST `/tools/{name}/run` | Araçlar |
| GET/POST | `/models` · `/models/active` | Modeller, aktif model |
| GET | `/tasks` · `/tasks/{id}` | Görevler |
| GET/POST/DELETE | `/memory` | Kalıcı hafıza |
| GET | `/history` | Model çağrı geçmişi (süre/token) |

## Mimari (modüler)

```
app/
├── main.py              # FastAPI, router'lar, statik, /ui
├── config.py            # ayarlar (127.0.0.1, model, DB, workspace)
├── db.py                # SQLite şema + bağlantı
├── repositories.py      # veri katmanı (PostgreSQL'e geçişe hazır)
├── ollama_client.py     # Ollama istemcisi (süre/token meta)
├── schemas.py           # API modelleri
├── engine/              # Agent Engine
│   ├── core.py          #   tüm yöneticileri birleştirir (engine)
│   ├── agent_manager.py #   görev → araç seçimi → çalıştırma → kayıt
│   ├── model_manager.py #   model listele/seç/bilgi
│   ├── prompt_manager.py#   sistem/planlayıcı prompt'ları
│   ├── memory_manager.py#   oturum + kalıcı hafıza, bağlam
│   └── task_manager.py  #   görev durumları
├── tools/               # merkezi Tool Registry
│   ├── basic.py         #   calculator, current_time, text_stats
│   ├── files.py         #   read/create_file, read_json/csv (sandbox)
│   ├── data.py          #   csv_analyze
│   └── web.py           #   web_search (arayüz, henüz bağlı değil)
├── routers/             # API endpoint'leri
└── web/                 # /ui arayüzü (HTML + vanilla JS + CSS)
```

**Yeni araç eklemek** için `app/tools/` içine bir `Tool` yazıp `TOOLS` listesine eklemek yeterli; ana ajan kodu değişmez.

## Güvenlik

- Servis yalnızca `127.0.0.1`.
- Dosya araçları yalnızca `workspace/` içinde çalışır; dışarı çıkış (`..`, mutlak yol) reddedilir.
- Keyfî terminal komutu yok, ağ erişimi yok (web_search henüz bağlı değil).
- Dış/ücretli AI API yok, API anahtarı yok.

## Test

```bash
uv run pytest -q                 # birim testler (Ollama gerekmez)
RUN_LIVE=1 uv run pytest -q      # canlı boru hattı testi dahil
```

## Not — model kalitesi

Başlangıç modeli `qwen2.5:3b` küçüktür; araç seçimini doğru yapar ama sayı/metin okumada ara sıra şaşabilir. Doğruluk gerektiğinde Models ekranından 7B–8B modele geçilebilir (`ollama pull qwen2.5:7b`).
