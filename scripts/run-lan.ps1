# Explicitly requested LAN launch; never install into global Python or open a firewall.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Original = Join-Path (Split-Path -Parent $Root) "chesslab"
$Python = Join-Path $Root "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    $Python = Join-Path $Original "venv\Scripts\python.exe"
}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "ChessLab virtual environment is missing; no global installation attempted."
}
$LocalDeps = Join-Path $Root "data\runtime-deps"
$env:PYTHONPATH = if (Test-Path -LiteralPath $LocalDeps -PathType Container) { "$Root;$LocalDeps" } else { $Root }
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:CHESSLAB_ENGINE_DIR = Join-Path $Original "engines"
$env:CHESSLAB_MODEL_DIR = Join-Path $Original "model"
$env:CHESSLAB_DB = Join-Path $Root "data\lan-games.sqlite3"
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
Write-Host "LAN mode: port 8000, separate local history. No firewall changes made."
& $Python -B -m uvicorn server.main:app --host 0.0.0.0 --port 8000
exit $LASTEXITCODE
