# 제거할 때 사용자 폴더를 지우는 부분(desktop_v3\build\installer.nsh)을 시험한다.
# 실제 %APPDATA%\ohdo 와 실제 비밀값은 건드리지 않는다 — 다른 이름의 폴더·자격 증명으로 같은 매크로를 돌린다.
#   pwsh -NoProfile -File devloop\scenarios\ux\uninstall_check.ps1
$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$nsh = Join-Path $root "desktop_v3\build\installer.nsh"
$makensis = Get-ChildItem "$env:LOCALAPPDATA\electron-builder\Cache\nsis" -Recurse -Filter makensis.exe -ErrorAction SilentlyContinue |
    Where-Object { $_.DirectoryName -notmatch '\\Bin$' } | Select-Object -First 1
if (-not $makensis) { Write-Host "건너뜀: makensis 가 없습니다 (설치 파일을 한 번 만들면 생깁니다)"; exit 0 }

$dirName = "ohdo_uninstall_check"; $vault = "ohdo-uninstall-check.test"; $other = "ohdo-uninstall-other.test"
$data = Join-Path $env:APPDATA $dirName
$real = Join-Path $env:APPDATA "ohdo"
$work = Join-Path ([IO.Path]::GetTempPath()) ("ohdo_unchk_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory $work | Out-Null
$failed = @()
function Check($name, $ok) { if ($ok) { Write-Host "  [통과] $name" } else { Write-Host "  [실패] $name"; $script:failed += $name } }
function Creds { (cmdkey /list | Out-String) }
function Seed {
    New-Item -ItemType Directory (Join-Path $data "data") -Force | Out-Null
    Set-Content (Join-Path $data "data\task.json") "{}"
    cmdkey /generic:$vault /user:a /pass:x | Out-Null
    cmdkey /generic:"label@$vault" /user:label /pass:x | Out-Null
    cmdkey /generic:$other /user:a /pass:x | Out-Null
}
function Build($mode) {
    $exe = Join-Path $work "$mode.exe"
    $nsi = Join-Path $work "$mode.nsi"
    @"
Unicode true
!include LogicLib.nsh
!define OHDO_DATA_DIR "$dirName"
!define OHDO_VAULT "$vault"
!include "$nsh"
Name "check"
OutFile "$exe"
RequestExecutionLevel user
Section
  !insertmacro $mode
SectionEnd
"@ | Set-Content $nsi -Encoding utf8
    & $makensis.FullName -INPUTCHARSET UTF8 -V2 $nsi | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $exe)) { throw "$mode 만들기 실패" }
    return $exe
}
try {
    $realBefore = if (Test-Path $real) { (Get-ChildItem $real -Force | Measure-Object).Count } else { -1 }

    Write-Host "== 조용한 제거(/S): 묻지 않고 남긴다"
    Seed
    Start-Process (Build "ohdoAskDeleteData") -ArgumentList "/S" -Wait
    Check "폴더가 남음" (Test-Path (Join-Path $data "data\task.json"))
    Check "비밀값이 남음" ((Creds) -match [regex]::Escape("label@$vault"))

    Write-Host "== '예'를 고른 경우: 폴더와 비밀값을 지운다"
    Seed
    Start-Process (Build "ohdoDeleteData") -ArgumentList "/S" -Wait
    $after = Creds
    Check "폴더가 지워짐" (-not (Test-Path $data))
    Check "비밀값 두 개가 지워짐" (-not ($after -match [regex]::Escape("=$vault")) -and -not ($after -match [regex]::Escape("label@$vault")))
    Check "다른 프로그램의 자격 증명은 그대로" ($after -match [regex]::Escape($other))
    $realAfter = if (Test-Path $real) { (Get-ChildItem $real -Force | Measure-Object).Count } else { -1 }
    Check "실제 ohdo 폴더는 그대로 ($realBefore → $realAfter)" ($realBefore -eq $realAfter)
}
finally {
    foreach ($t in $vault, "label@$vault", $other) { cmdkey /delete:$t 2>$null | Out-Null }
    Remove-Item $data -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}
if ($failed.Count) { Write-Host "실패 $($failed.Count)개"; exit 1 }
Write-Host "모두 통과"; exit 0
