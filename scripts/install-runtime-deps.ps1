# Provision only the pinned archive decoder in this checkout, never global Python.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Original = Join-Path (Split-Path -Parent $Root) "chesslab"
$Python = Join-Path $Original "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "ChessLab virtual environment is missing; no global installation attempted."
}
$Target = Join-Path $Root "data\runtime-deps"
& $Python -B -m pip --isolated install --no-deps --only-binary=:all: --index-url https://pypi.org/simple --target $Target zstandard==0.25.0 --disable-pip-version-check --no-cache-dir
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$env:PYTHONPATH = "$Root;$Target"
& $Python -B -c "import zstandard; assert zstandard.__version__ == '0.25.0'; print('Local decoder:', zstandard.__version__, zstandard.__file__)"
exit $LASTEXITCODE
