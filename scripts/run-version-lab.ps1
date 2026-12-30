# Launch the local, isolated version-testing environment.
param([ValidateRange(1024,65535)][int]$Port=8002)
$ErrorActionPreference="Stop"
$Root=Split-Path -Parent $PSScriptRoot
$Original=Join-Path (Split-Path -Parent $Root) "chesslab"
$Python=Join-Path $Original "venv\Scripts\python.exe"
if ($env:CHESSLAB_PYTHON) { $Python=$env:CHESSLAB_PYTHON }
elseif (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { $Python=Join-Path $Root ".venv\Scripts\python.exe" }
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {throw "Original virtual environment not found"}
Set-Location -LiteralPath $Root
& $Python -B scripts\version_lab.py --port $Port
exit $LASTEXITCODE
