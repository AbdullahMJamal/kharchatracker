# KharchaTracker

**Offline Roman Urdu + English personal finance ledger for Pakistan.**

Fine-tuned **Qwen3-1.7B** (LoRA → **Q4_K_M** GGUF via Ollama) turns messy spending talk into structured PKR transactions. Deterministic **Python / SQLite** owns every rupee of math — KPIs, budgets, date filters, person-wise *udhaar*, and Ask-Your-Ledger facts.

[![License: MIT](https://img.shields.io/badge/License-MIT-0B1F1A.svg)](LICENSE)
[![Model: Qwen3-1.7B Q4_K_M](https://img.shields.io/badge/Model-Qwen3--1.7B%20Q4__K__M-1A6B5A.svg)](https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker)
[![Runtime: Ollama](https://img.shields.io/badge/Runtime-Ollama-111111.svg)](https://ollama.com)
[![Hackathon: Qwen Local 2026](https://img.shields.io/badge/Hackathon-Qwen%20Local%202026-1E40AF.svg)](https://junaiddshaukat.github.io/finetune-anywhere/certificates)

| | |
|--|--|
| **App** | http://127.0.0.1:8000 |
| **Demo video** | [Watch walkthrough](https://lnkd.in/p/d_Y6azaB) |
| **Weights** | [ModelScope — `Abdullah_AMJ/kharchatracker`](https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker) |
| **License** | MIT |

## Verified Hackathon Credential

| | |
|---|---|
| **Event** | Qwen Local Hackathon 2026 (Qwen Pakistan) |
| **Recipient** | Abdullah Muhammad Jamal |
| **Certificate ID** | `QLH26-046-1` (Issued 7 December 2026) |
| **Verification** | [junaiddshaukat.github.io/finetune-anywhere/certificates](https://junaiddshaukat.github.io/finetune-anywhere/certificates) |

<p align="center">
  <img src="docs/assets/qwen-local-hackathon-2026-certificate.png" alt="Qwen Local Hackathon 2026 Certificate of Participation for Abdullah Muhammad Jamal — Certificate ID QLH26-046-1" width="650" />
</p>

## Why it exists

Pakistani everyday spend is messy:

> *“Dhai hazar ka Foodpanda, panch sau Bykea, sister ko diye saade teen hazar, dost ko 2k udhaar”*

Cloud finance apps miss Roman Urdu amounts, family Raast transfers, and *udhaar* culture — and they ask you to upload private money talk. KharchaTracker keeps parsing and coaching **fully local** on a laptop CPU.

## What you get

| Surface | What it does |
|---------|----------------|
| **Smart Input** | Paste / speak messy Roman Urdu + English → multi-item PKR JSON |
| **Ask Your Ledger** | Natural-language Q&A grounded in SQLite facts (LLM phrases; Python computes) |
| **Udhaar by person** | Track `loan_given` / repayments; settle per person |
| **Monthly budgets** | Category limits with overspend alerts |
| **Date ranges** | Today · This Week · This Month · All Time |
| **Offline Voice-to-Ledger** | Mic → local `faster-whisper` → fine-tuned GGUF → SQLite |
| **Insights coach** | Practical savings phrasing over exact aggregates |
| **CSV export + demo seed** | One-click sample data and ledger export |

## Hybrid architecture

Language understanding is the model's job. Money math is never hallucinated.

```
Mic / text
   │
   ├─(optional)──► faster-whisper (small, CPU int8)
   │
   ▼
Ollama `kharchatracker`  (fine-tuned Qwen3-1.7B Q4_K_M)
   │  parse → validated JSON
   │  ask / insights → phrasing only
   ▼
Python + SQLite ledger
   exact KPIs · budgets · udhaar · date filters · Ask facts
```

| Layer | Role |
|-------|------|
| Fine-tuned Qwen3-1.7B LoRA → Q4_K_M (Ollama) | Parse Roman Urdu / English → JSON; phrase Ask & Insights |
| faster-whisper (optional) | Offline speech → text (`POST /api/voice`) |
| Python + SQLite | Exact PKR aggregates, budgets, person-wise udhaar, date ranges |

## Quick start

**Requirements:** [Ollama](https://ollama.com), Python 3.10+, and the GGUF next to `Modelfile`.

```bash
# 1) Download weights (~1.1 GB) if missing
ms download Abdullah_AMJ/kharchatracker Qwen3-1.7B.Q4_K_M.gguf --local-dir .
# or open: https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker

# 2) One-command setup + launch
./setup.sh          # Linux / WSL / macOS
# or
.\setup.ps1         # Windows PowerShell
```

Setup creates/updates the local Ollama model (`ollama create kharchatracker -f Modelfile`), installs deps into `.venv`, and starts FastAPI at **http://127.0.0.1:8000**.

Already set up?

```bash
./run.sh            # Linux / WSL / macOS
.\run.ps1           # Windows PowerShell
```

### Offline voice

1. Tap the mic on **Smart Input** or **Ask Your Ledger**
2. Speak Roman Urdu / English; tap again to stop
3. Audio is transcribed **locally** via `POST /api/voice`
4. Transcript fills the input and auto-runs **Parse** or **Ask**

`faster-whisper` ships with `requirements.txt`. If STT is unavailable, the API returns `503` with an install hint and the UI falls back to browser `SpeechRecognition` when available.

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

## Local GGUF benchmark

Field-exact eval on **100** held-out prompts / **384** transactions — `Q4_K_M` in Ollama, CPU, thinking disabled:

| Metric | Score |
|--------|------:|
| Valid JSON | **100.0%** |
| Amount accuracy | **98.4%** |
| Type accuracy | **97.7%** |
| Category accuracy | **98.7%** |
| `is_estimated` accuracy | **99.7%** |
| Median multi-item latency | **13.7 s** |

Source of truth: [`local_gguf_benchmark.json`](local_gguf_benchmark.json). Re-run with [`benchmark_local_gguf.py`](benchmark_local_gguf.py).

## Weights & artifacts

| Artifact | Location |
|----------|----------|
| ModelScope repo | [`Abdullah_AMJ/kharchatracker`](https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker) |
| Local GGUF | `Qwen3-1.7B.Q4_K_M.gguf` (gitignored) |
| Ollama create | `ollama create kharchatracker -f Modelfile` |
| Showcase card | [`showcase_submission/`](showcase_submission/) |

## Project layout

```
kharchatracker/
├── backend/           # FastAPI + SQLite analytics + Ollama client + voice STT
├── frontend/          # Single-page dashboard (Smart Input, Ask, budgets, udhaar)
├── Modelfile          # Ollama recipe for the fine-tuned Q4_K_M GGUF
├── docs/assets/       # Certificate + docs media
├── setup.sh / .ps1    # One-command bootstrap
└── run.sh / .ps1      # Launch only
```

Key APIs: `POST /api/parse` · `POST /api/voice` · `POST /api/ask` · `POST /api/insights` · `GET /api/dashboard` · `GET|POST /api/budgets` · `GET /api/udhaar`

## Why this fits Qwen Local Hackathon 2026

1. **Real local model** — fine-tuned Qwen3-1.7B GGUF, not a cloud API wrapper
2. **Pakistan-specific** — Roman Urdu amounts, family transfers, udhaar
3. **Honest hybrid** — LLM for language; Python for money math
4. **Daily-driver UI** — budgets, date filters, person udhaar, ask-your-ledger, offline voice

## License

MIT — see [`LICENSE`](LICENSE).
