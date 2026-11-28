# KharchaTracker

**Locally run Roman Urdu + English personal finance ledger.** Fine-tuned **Qwen3-1.7B** (LoRA → **Q4_K_M** GGUF via Ollama) parses messy spending text into structured PKR transactions. Deterministic **Python/SQLite** owns all accounting: KPIs, monthly budgets, date range filters, person-wise *udhaar* settlement, and SQLite-grounded Ask-Your-Ledger Q&A.

| | |
|--|--|
| License | MIT |
| App | http://127.0.0.1:8000 |
| Demo video | [https://lnkd.in/p/d_Y6azaB](https://lnkd.in/p/d_Y6azaB) |
| ModelScope repo | `Abdullah_AMJ/kharchatracker` |
| ModelScope GGUF | https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker |

## Problem

Pakistani everyday spend is messy: *“Dhai hazar ka Foodpanda, panch sau Bykea, sister ko diye saade teen hazar, dost ko 2k udhaar”*. Cloud finance apps miss Roman Urdu, family Raast transfers, and udhaar culture — and they require uploading private money talk. KharchaTracker keeps parsing + coaching **100% offline** on a laptop CPU.

## Hybrid architecture

```
User text ──► Ollama kharchatracker (fine-tuned Qwen3-1.7B Q4_K_M) ──► SQLite ledger
                                                                          │
Ask / Insights ◄── local LLM phrasing ◄── Python facts (exact PKR)
Budgets / KPIs / Udhaar-by-person / date filters ── deterministic only
```

| Layer | Role |
|-------|------|
| Fine-tuned Qwen3-1.7B LoRA → Q4_K_M GGUF (Ollama) | Parse Roman Urdu / English → validated JSON; phrase Ask / Insights |
| Python + SQLite | Exact PKR aggregates, budgets, person-wise udhaar settle, date ranges |

Product surfaces: date range filter (`Today | This Week | This Month | All Time`), person-wise udhaar settlement, Ask-Your-Ledger chat, practical savings coach, monthly budgets, offline Voice-to-Ledger.

## Offline Voice-to-Ledger

```
Mic → Local faster-whisper (int8 CPU) → Fine-tuned Qwen3-1.7B GGUF → Deterministic SQLite Ledger
```

Speak into Smart Input or Ask Your Ledger. Audio is transcribed offline via `POST /api/voice` (`faster-whisper` small / CPU int8, lazy-loaded), then the transcript is parsed or answered by the local GGUF + SQLite stack. No cloud STT; the fine-tuned model weights are unchanged.

## Dataset & training

| Split | Rows | Notes |
|-------|------|--------|
| Train | **615** | Multi-item batches, fuzzy amounts (`around` / `taqreeban`), transfers vs loans |
| Validation | **50** | Held-out during LoRA |
| Unseen test | **100** prompts / **384** transactions | Never seen in training; local GGUF bench |

| Setting | Value |
|---------|--------|
| Base | `Qwen/Qwen3-1.7B` |
| Adapter | LoRA **r=16**, **alpha=32** |
| Epochs | **3** |
| LR | `2e-4` |
| Max seq length | 1024 |
| Batch / accum | 1 / 4 |
| Thinking | disabled (`enable_thinking: false`) |
| Final validation loss | **0.089880** |
| Export | GGUF **Q4_K_M** (~1.1 GB) → Ollama `kharchatracker` |

## Local GGUF benchmark (n=100 held-out)

Field-exact eval on **100** unseen prompts / **384** transactions, `Q4_K_M` in Ollama, CPU, thinking disabled:

| Metric | Score |
|--------|------:|
| Valid JSON | **100.0%** |
| Amount accuracy | **98.4%** |
| Type accuracy | **97.7%** |
| Category accuracy | **98.7%** |
| `is_estimated` accuracy | **99.7%** |
| Median multi-item latency | **13,658.4 ms** |

Source: `local_gguf_benchmark.json`.

## Weights & demo

| Artifact | Location |
|----------|----------|
| ModelScope repo id | `Abdullah_AMJ/kharchatracker` |
| ModelScope GGUF URL | https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker |
| Demo video | `<DEMO_VIDEO_URL>` |
| Download | `ms download Abdullah_AMJ/kharchatracker Qwen3-1.7B.Q4_K_M.gguf --local-dir .` |
| Create Ollama model | `ollama create kharchatracker -f Modelfile` |

## Run locally

```bash
# Linux / WSL / macOS
./setup.sh

# Windows PowerShell
.\setup.ps1
```

Setup checks Ollama, downloads guidance if the GGUF is missing, creates/updates `kharchatracker`, installs Python deps (`.venv` or active env), and starts FastAPI at **http://127.0.0.1:8000**.

**License:** MIT

## Why this fits the hackathon

1. **Real local model** — fine-tuned Qwen3-1.7B GGUF, not a cloud API wrapper  
2. **Pakistan-specific** — Roman Urdu amounts, family transfers, udhaar  
3. **Honest hybrid** — LLM for language; Python for money math  
4. **Daily-driver UI** — budgets, date filters, person udhaar, ask-your-ledger  
