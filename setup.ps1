# KharchaTracker one-command setup (Windows PowerShell)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$GGUF = "Qwen3-1.7B.Q4_K_M.gguf"
$ModelScopeRepoId = "Abdullah_AMJ/kharchatracker"
$ModelScopeGgufUrl = "https://www.modelscope.cn/models/Abdullah_AMJ/kharchatracker"

Write-Host "==> KharchaTracker setup"
Write-Host "    root: $PSScriptRoot"

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Host "ERROR: ollama not found in PATH."
  Write-Host "Install from https://ollama.com then re-run .\setup.ps1"
  exit 1
}

if (-not (Test-Path $GGUF)) {
  Write-Host "ERROR: missing $GGUF next to Modelfile."
  Write-Host ""
  Write-Host "Download the fine-tuned Q4_K_M GGUF into this folder, then re-run .\setup.ps1:"
  Write-Host ""
  Write-Host "  # Option A — ModelScope CLI (preferred)"
  Write-Host "  ms download $ModelScopeRepoId $GGUF --local-dir ."
  Write-Host ""
  Write-Host "  # Option B — browser / wget / curl"
  Write-Host "  # Open: $ModelScopeGgufUrl"
  Write-Host "  # Save as: .\$GGUF"
  Write-Host ""
  Write-Host "Then create the local Ollama model (setup does this automatically once the file exists):"
  Write-Host "  ollama create kharchatracker -f Modelfile"
  exit 1
}

try {
  Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 3 | Out-Null
  Write-Host "==> Ollama already running"
} catch {
  Write-Host "==> Starting Ollama serve..."
  Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
  $ready = $false
  for ($i = 1; $i -le 30; $i++) {
    try {
      Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 2 | Out-Null
      $ready = $true
      Write-Host "==> Ollama is up"
      break
    } catch {
      Start-Sleep -Seconds 1
    }
  }
  if (-not $ready) {
    Write-Host "ERROR: Ollama did not become ready."
    exit 1
  }
}

Write-Host "==> Creating / updating local model kharchatracker from Modelfile..."
& ollama create kharchatracker -f Modelfile

if (Test-Path ".venv") {
  $activate = Join-Path $PSScriptRoot ".venv\Scripts\Activate.ps1"
  . $activate
} elseif ($env:VIRTUAL_ENV) {
  Write-Host "==> Using active virtualenv: $env:VIRTUAL_ENV"
} else {
  Write-Host "==> Creating .venv"
  if (Get-Command uv -ErrorAction SilentlyContinue) {
    & uv venv .venv
  } else {
    & python -m venv .venv
  }
  $activate = Join-Path $PSScriptRoot ".venv\Scripts\Activate.ps1"
  . $activate
}

Write-Host "==> Installing Python requirements"
if (Get-Command uv -ErrorAction SilentlyContinue) {
  & uv pip install -r requirements.txt
} else {
  & python -m pip install -q -r requirements.txt
}

Write-Host "==> Starting FastAPI on http://127.0.0.1:8000"
& uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
