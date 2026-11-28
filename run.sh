#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

echo "==> KharchaTracker startup"

if ! command -v ollama >/dev/null 2>&1; then
  echo "ERROR: ollama not found in PATH. Install Ollama first."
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

if ! ollama list 2>/dev/null | awk '{print $1}' | grep -qx 'kharchatracker' \
  && ! ollama list 2>/dev/null | awk '{print $1}' | grep -q '^kharchatracker:'; then
  echo "==> Creating local model kharchatracker from Modelfile..."
  ollama create kharchatracker -f Modelfile
else
  echo "==> Model kharchatracker present"
fi

if [[ ! -d .venv ]]; then
  echo "==> Creating .venv"
  if command -v uv >/dev/null 2>&1; then
    uv venv .venv
  else
    python3 -m venv .venv
  fi
fi
# shellcheck disable=SC1091
source .venv/bin/activate
if command -v uv >/dev/null 2>&1; then
  uv pip install -r requirements.txt
else
  pip install -q -r requirements.txt
fi

echo "==> Starting FastAPI on http://127.0.0.1:8000"
exec uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
