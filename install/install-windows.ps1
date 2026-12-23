# Pocket spirit installer for Windows. Run it through install-windows.bat.
# Add -Light for 8 GB laptops (it picks this by itself when memory is low). Safe to run again.
param([switch]$Light)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:Path = "$env:USERPROFILE\.local\bin;$env:LOCALAPPDATA\Programs\Ollama;$env:Path"
$Kokoro = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
function Step($t) { Write-Host "`n== $t ==" -ForegroundColor Magenta }

$GB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($GB -lt 12) { $Light = $true }
Write-Host "Pocket spirit setup. This laptop has $GB GB of memory$(if ($Light) {', so it gets the lighter setup'})."
Write-Host "It downloads about 6 GB and takes 30 to 60 minutes. Keep this window open."

Step "1/5 Ollama (the brain)"
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Host "Ollama isn't installed. Opening its download page."
  Write-Host "Install it, open it once, then run this installer again."
  Start-Process "https://ollama.com/download"
  exit 1
}
for ($i = 0; $i -lt 30; $i++) { try { ollama list *> $null; if ($LASTEXITCODE -eq 0) { break } } catch {}; Start-Sleep 1 }

Step "2/5 uv (Python manager)"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}
uv --version

Step "3/5 Python packages"
Set-Location spirit
if (-not (Test-Path .venv)) { uv venv --python 3.12 }
uv pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Installing the Python packages failed." }

Step "4/5 Voice (Kokoro, about 350 MB)"
New-Item -ItemType Directory -Force voices | Out-Null
foreach ($f in "kokoro-v1.0.onnx", "voices-v1.0.bin") {
  if (-not (Test-Path "voices\$f")) { Write-Host "Downloading $f..."; Invoke-WebRequest -Uri "$Kokoro/$f" -OutFile "voices\$f" }
}

Step "5/5 Brain and ears (the big downloads)"
$Model = "gemma3:4b"; $Whisper = "large-v3-turbo"
if ($Light) { $Model = "gemma3:1b"; $Whisper = "small" }
ollama pull $Model
Write-Host "Downloading Whisper $Whisper (no progress bar, it can take a while)..."
uv run python -c "from faster_whisper import WhisperModel; WhisperModel('$Whisper', device='cpu', compute_type='int8'); print('Whisper ready')"
if ($Light) {
  uv run python -c "import json; p='character.json'; c=json.load(open(p, encoding='utf-8')); c['model']='$Model'; c['whisper_model']='$Whisper'; json.dump(c, open(p, 'w', encoding='utf-8'), indent=2, ensure_ascii=False); print('character.json set to the lighter setup')"
}

Write-Host "`nAll set. Start your spirit with start-windows.bat." -ForegroundColor Green
Write-Host "When Windows Firewall asks about Python, tick Private networks and click Allow access."
