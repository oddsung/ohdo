# 설치본을 처음부터 끝까지 만든다 (docs/BUILD.md 1~3단계를 한 번에).
#   powershell -File desktop_v3\build\make.ps1              풀린 앱만 (release\win-unpacked, 시험용)
#   powershell -File desktop_v3\build\make.ps1 -Installer   설치 파일까지 (release\ohdo-<버전>-setup.exe)
# 올리지는 않는다. 어느 단계든 실패하면 멈춘다.
param([switch]$Installer)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $root

function Step($name, [scriptblock]$run) {
    Write-Host "== $name"
    & $run
    if ($LASTEXITCODE -ne 0) { throw "$name 실패 (exit $LASTEXITCODE)" }
}

Step "실행기 만들기" { & .venv\Scripts\python.exe -m PyInstaller desktop_v3\build\ohdo-bridge.spec --noconfirm --log-level WARN }

Write-Host "== 실행기 복사"
$bridge = "desktop_v3\build\pybridge"
if (Test-Path $bridge) { Remove-Item $bridge -Recurse -Force }
New-Item -ItemType Directory $bridge | Out-Null
Copy-Item dist\ohdo-bridge\* $bridge -Recurse -Force
$config = Get-ChildItem "$bridge\_internal\config" -File | ForEach-Object Name
if ($config -contains "settings.json") { throw "실행기에 settings.json(API 키)이 들어 있습니다." }

Step "실행기 안에서 라이브러리 확인" { & .venv\Scripts\python.exe -X utf8 devloop\scenarios\ux\frozen_check.py }

Set-Location desktop_v3
if ($Installer) { Step "설치 파일 만들기" { npm run dist } }
else { Step "풀린 앱 만들기" { npm run dist:dir } }
Write-Host "완료: $root\desktop_v3\release"
