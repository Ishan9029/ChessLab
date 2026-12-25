# Develop without modifying or using the original app's history.
param(
    [ValidateRange(1024, 65535)][int]$Port = 8001,
    [switch]$Check
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Original = Join-Path (Split-Path -Parent $Root) "chesslab"
$Python = Join-Path $Original "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Existing ChessLab virtual environment not found. No installation attempted."
}
$LocalDeps = Join-Path $Root "data\runtime-deps"
$env:PYTHONPATH = if (Test-Path -LiteralPath $LocalDeps -PathType Container) { "$Root;$LocalDeps" } else { $Root }
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:CHESSLAB_ENGINE_DIR = Join-Path $Original "engines"
$env:CHESSLAB_MODEL_DIR = Join-Path $Original "model"
$env:CHESSLAB_DB = Join-Path $Root "data\dev-games.sqlite3"
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
$env:PORT = [string]$Port
if ($Check) {
    & $Python -B -c "from server.main import app; from server.registry import list_engines; print(app.title, [e.name for e in list_engines(available_only=True)])"
    exit $LASTEXITCODE
}
Write-Host "ChessLab development: http://127.0.0.1:$Port"
Write-Host "Uses separate local history; the original app stays untouched."
& $Python -B -m uvicorn server.main:app --host 127.0.0.1 --port $Port
exit $LASTEXITCODE

