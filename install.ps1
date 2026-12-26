# CapForge installer for Windows (experimental: please report problems on GitHub).
# Run it from the CapForge folder in PowerShell:
#
#   powershell -ExecutionPolicy Bypass -File install.ps1          everything (local + offline engines)
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Light   only the app (free Groq cloud engine)
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Cpu     never install the NVIDIA GPU libraries
#
# Running it again updates CapForge.
param([switch]$Light, [switch]$Cpu)
$ErrorActionPreference = "Stop"

$AppDir = $PSScriptRoot
$Data = Join-Path $env:APPDATA "CapForge"
$Venv = Join-Path $Data "venv"
$VPy = Join-Path $Venv "Scripts\python.exe"

function Say($msg) { Write-Host ">> $msg" -ForegroundColor Magenta }
function Fail($msg) { Write-Host "Error: $msg" -ForegroundColor Red; exit 1 }
$check = "import sys; sys.exit(sys.version_info < (3, 10))"

# ---- requirements
$PyExe = $null; $PyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c $check
    if ($LASTEXITCODE -eq 0) { $PyExe = "py"; $PyArgs = @("-3") }
}
if (-not $PyExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    & python -c $check
    if ($LASTEXITCODE -eq 0) { $PyExe = "python" }
}
if (-not $PyExe) {
    Fail "CapForge needs Python 3.10 or newer. Install it with:  winget install Python.Python.3.12   then open a new PowerShell window and run this again."
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Fail "ffmpeg is missing. Install it with:  winget install Gyan.FFmpeg   then open a new PowerShell window and run this again."
}

# ---- Python environment
Say "Python environment: $Venv"
New-Item -ItemType Directory -Force -Path $Data | Out-Null
if (-not (Test-Path $VPy)) {
    & $PyExe @PyArgs -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Fail "Couldn't create the Python environment." }
}
& $VPy -m pip install -q --upgrade pip

$extras = ""
if (-not $Light) {
    $extras = "local,english"
    if (-not $Cpu -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
        Say "NVIDIA GPU found: adding the CUDA libraries for the local engine"
        $extras += ",gpu"
    }
}
$target = if ($extras) { "$AppDir[$extras]" } else { $AppDir }
Say "Installing CapForge (the first time takes a few minutes)"
& $VPy -m pip install -q -e $target
if ($LASTEXITCODE -ne 0) { Fail "pip couldn't install CapForge (see the messages above)." }

# ---- Resolve script
Say "Adding 'CapForge 0 - Connect' to Resolve's Workspace > Scripts menu"
& $VPy -c "from capforge import resolve_link; resolve_link.install_scripts(); print('   ', resolve_link.SCRIPTS_DIR)"
if ($LASTEXITCODE -ne 0) { Fail "Couldn't write the Resolve script." }

# ---- Start Menu shortcut
$exe = Join-Path $Venv "Scripts\capforge.exe"
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Programs")) "CapForge.lnk"))
$lnk.TargetPath = $exe
$lnk.WorkingDirectory = $Data
$lnk.IconLocation = Join-Path $AppDir "capforge\assets\capforge.ico"
$lnk.Description = "AI captions for DaVinci Resolve"
$lnk.Save()

Write-Host ""
Write-Host "Done! Next steps:"
Write-Host "  1. Restart DaVinci Resolve if it's open (it only looks for new scripts when it starts)."
Write-Host "  2. Start CapForge from the Start Menu."
Write-Host "  3. The 'Get set up' card in CapForge walks you through the rest."
if ($Light) { Write-Host "  (Light install: pick a Groq engine and paste a free key in Settings.)" }
