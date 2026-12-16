# One-time setup for Hiyori, the local AI anime companion.
# Creates the Python environment, installs Electron, downloads the AI models and makes shortcuts.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Step($text) { Write-Host "`n=== $text" -ForegroundColor Magenta }

Step 'Checking Python 3.11'
$py = $null
try { $v = & py -3.11 --version 2>$null; if ($LASTEXITCODE -eq 0) { $py = @('py', '-3.11') } } catch {}
if (-not $py) {
  try { $v = & python --version 2>$null; if ($v -match '3\.(10|11|12)') { $py = @('python') } } catch {}
}
if (-not $py) {
  Write-Host 'Python 3.11 is required. Install it from https://www.python.org/downloads/ (tick "Add to PATH") and run setup again.' -ForegroundColor Red
  exit 1
}

if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) {
  Step 'Creating Python environment (.venv)'
  & $py[0] $py[1..9] -m venv "$Root\.venv"
}
$venvPy = "$Root\.venv\Scripts\python.exe"
Step 'Installing Python packages (this can take a few minutes)'
& $venvPy -m pip install --upgrade pip --quiet
& $venvPy -m pip install -r "$Root\requirements.txt"

Step 'Installing the desktop shell (Electron)'
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
  Write-Host 'Node.js is required. Install the LTS version from https://nodejs.org and run setup again.' -ForegroundColor Red
  exit 1
}
Push-Location "$Root\app"
npm install --ignore-scripts --no-fund --no-audit
Pop-Location

Step 'Downloading AI models, voice and Live2D models (~4 GB the first time)'
& $venvPy "$Root\scripts\download_models.py"

Step 'Creating shortcuts'
& powershell -NoProfile -ExecutionPolicy Bypass -File "$Root\scripts\create_shortcuts.ps1"

Write-Host "`nSetup complete! Start her with the 'Hiyori' shortcut on your desktop." -ForegroundColor Green
