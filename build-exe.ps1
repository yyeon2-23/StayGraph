$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$exeTarget = Join-Path $PSScriptRoot 'StayGraph.exe'
$runningTarget = Get-Process -Name StayGraph -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exeTarget }
if ($runningTarget) { throw 'StayGraph 실행 관리자에서 프로그램을 종료한 뒤 다시 빌드해주세요.' }
python scripts/export_portable_model.py
if ($LASTEXITCODE -ne 0) { throw '추천 모델 변환 검증에 실패했습니다.' }
python -m unittest discover -s tests -q
if ($LASTEXITCODE -ne 0) { throw '기본 기능 테스트에 실패했습니다.' }
python -m PyInstaller --noconfirm --distpath . --workpath .build-exe StayGraph.spec
if ($LASTEXITCODE -ne 0) { throw '실행 파일 생성에 실패했습니다.' }
$exeReport = Join-Path $PSScriptRoot 'artifacts\exe-self-test.json'
$exeCheck = Start-Process -FilePath $exeTarget -ArgumentList @('--self-test', ('"' + $exeReport + '"')) -WindowStyle Hidden -Wait -PassThru
if ($exeCheck.ExitCode -ne 0) { throw '실행 파일 검증에 실패했습니다. artifacts\exe-self-test.json을 확인해주세요.' }
$exeResult = Get-Content -LiteralPath $exeReport -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $exeResult.passed -or -not $exeResult.frozen) { throw '실행 파일 검증 결과가 올바르지 않습니다.' }
Write-Output ('완료: ' + $exeTarget)
