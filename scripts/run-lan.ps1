# Start ChessLab so other devices on your Wi-Fi can connect.
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:PYTHONPATH = $Root

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python is not on PATH."
    exit 1
}

python -m pip install -q -r "$Root\requirements.txt"
if (Get-Command npm -ErrorAction SilentlyContinue) {
    if (Test-Path "$Root\web\package.json") {
        Push-Location "$Root\web"
        npm install
        npm run build
        Pop-Location
    }
}

Write-Host ""
Write-Host "Allow inbound TCP 8000 in Windows Firewall (Private) if phones cannot connect:"
Write-Host '  New-NetFirewallRule -DisplayName "ChessLab 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private'
Write-Host ""

python -m uvicorn server.main:app --host 0.0.0.0 --port 8000
