# KharchaTracker

Offline Pakistani personal finance ledger — Roman Urdu + English spending text → structured PKR transactions via a fine-tuned **Qwen3-1.7B** (Q4_K_M GGUF in Ollama). All money math stays in deterministic **Python/SQLite**.

**License:** MIT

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

## Quick start

```bash
./setup.sh          # Linux / WSL / macOS
# or
.\setup.ps1         # Windows PowerShell
```

App: **http://127.0.0.1:8000**

Requires [Ollama](https://ollama.com) and `Qwen3-1.7B.Q4_K_M.gguf` beside `Modelfile`. If the GGUF is missing:

```bash
ms download Abdullah_AMJ/kharchatracker Qwen3-1.7B.Q4_K_M.gguf --local-dir .
# or open: https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker
```

## Offline Voice-to-Ledger

```
Mic → Local faster-whisper (small, int8 CPU) → Fine-tuned Qwen3-1.7B GGUF → Deterministic SQLite Ledger
```

1. Tap the mic on **Smart Input** or **Ask Your Ledger**
2. Speak Roman Urdu / English; tap again to stop
3. Audio is transcribed **locally** via `POST /api/voice` (`faster-whisper`)
4. Transcript fills the input and auto-runs **Parse** or **Ask**

Optional dependency (installed with `requirements.txt`):

```bash
pip install faster-whisper python-multipart
```

If STT is not installed, the API returns `503` with an install hint and the UI falls back to browser `SpeechRecognition` when available.

## Hybrid architecture

| Layer | Role |
|-------|------|
| Fine-tuned Qwen3-1.7B LoRA → Q4_K_M (Ollama) | Parse / phrase Ask & Insights |
| faster-whisper (optional) | Offline speech → text |
| Python + SQLite | KPIs, budgets, udhaar, date filters, Ask facts |

## Weights

| Artifact | Location |
|----------|----------|
| ModelScope | [Abdullah_AMJ/kharchatracker](https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker) |
| Local file | `Qwen3-1.7B.Q4_K_M.gguf` (gitignored) |

## License

MIT — see `LICENSE`.
