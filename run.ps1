# KharchaTracker quick start (Windows PowerShell) — assumes model + deps already set up
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "==> KharchaTracker startup"

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Host "ERROR: ollama not found in PATH. Install Ollama first."
  exit 1
}

try {
  Invoke-WebRequest -Uri "http://localhost:11434/api/tags" -UseBasicParsing -TimeoutSec 3 | Out-Null
} catch {
  Write-Host "==> Starting Ollama serve..."
  Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
  Start-Sleep -Seconds 3
}

$modelList = & ollama list 2>$null
if ($modelList -notmatch '(?m)^kharchatracker(\s|:)') {
  Write-Host "==> Creating local model kharchatracker from Modelfile..."
  & ollama create kharchatracker -f Modelfile
} else {
  Write-Host "==> Model kharchatracker present"
}

if (Test-Path ".venv\Scripts\Activate.ps1") {
  . .\.venv\Scripts\Activate.ps1
} elseif ($env:VIRTUAL_ENV) {
  Write-Host "==> Using active virtualenv: $env:VIRTUAL_ENV"
} else {
  Write-Host "ERROR: no .venv found. Run .\setup.ps1 first."
  exit 1
}

Write-Host "==> Starting FastAPI on http://127.0.0.1:8000"
& uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
