#!/usr/bin/env bash
# KharchaTracker one-command setup (Linux / WSL / macOS)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

GGUF="Qwen3-1.7B.Q4_K_M.gguf"
MODELSCOPE_REPO_ID="Abdullah_AMJ/kharchatracker"
MODELSCOPE_GGUF_URL="https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker"

echo "==> KharchaTracker setup"
echo "    root: $ROOT"

if ! command -v ollama >/dev/null 2>&1; then
  echo "ERROR: ollama not found in PATH."
  echo "Install from https://ollama.com then re-run ./setup.sh"
  exit 1
fi

if [[ ! -f "$GGUF" ]]; then
  cat <<EOF
ERROR: missing $GGUF next to Modelfile.

Download the fine-tuned Q4_K_M GGUF into this folder, then re-run ./setup.sh:

  # Option A — ModelScope CLI (preferred)
  ms download ${MODELSCOPE_REPO_ID} ${GGUF} --local-dir .

  # Option B — browser / wget / curl
  # Open: ${MODELSCOPE_GGUF_URL}
  # Save as: ./${GGUF}

Then create the local Ollama model (setup does this automatically once the file exists):
  ollama create kharchatracker -f Modelfile
EOF
  exit 1
fi

if ! curl -sf http://localhost:11434/api/tags >/dev/null 2>&1; then
  echo "==> Starting Ollama serve..."
  nohup ollama serve >/tmp/ollama-kharcha.log 2>&1 &
  for i in $(seq 1 30); do
    if curl -sf http://localhost:11434/api/tags >/dev/null 2>&1; then
      echo "==> Ollama is up"
      break
    fi
    sleep 1
    if [[ "$i" -eq 30 ]]; then
      echo "ERROR: Ollama did not become ready. See /tmp/ollama-kharcha.log"
      exit 1
    fi
  done
else
  echo "==> Ollama already running"
fi

echo "==> Creating / updating local model kharchatracker from Modelfile..."
ollama create kharchatracker -f Modelfile

if [[ -d .venv ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
elif [[ -n "${VIRTUAL_ENV:-}" ]]; then
  echo "==> Using active virtualenv: $VIRTUAL_ENV"
else
  echo "==> Creating .venv"
  if command -v uv >/dev/null 2>&1; then
    uv venv .venv
  else
    python3 -m venv .venv
  fi
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

echo "==> Installing Python requirements"
if command -v uv >/dev/null 2>&1; then
  uv pip install -r requirements.txt
else
  python3 -m pip install -q -r requirements.txt
fi

echo "==> Starting FastAPI on http://127.0.0.1:8000"
exec uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
