$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$demoPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $demoPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 이상의 설치 상태를 확인해주세요.' }
}
& $demoPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw '필수 패키지를 설치하지 못했습니다.' }
Write-Host '브라우저에서 http://127.0.0.1:8765 를 여세요. 종료하려면 Ctrl+C를 누르세요.'
& $demoPython run.py
