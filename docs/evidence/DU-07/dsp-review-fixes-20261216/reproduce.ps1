param(
    [string]$RunName = ("replay-" + (Get-Date -Format "yyyyMMdd-HHmmss")),
    [string]$Python = "C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05\.venv\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "../../../..")).Path
$OldLocation = Get-Location
try {
    Set-Location $Root
    if (-not (Test-Path $Python)) { throw "Existing DU05 Python was not found; do not install implicitly." }
    $Evidence = "docs/evidence/DU-07/dsp-review-fixes-20261216"
    $Runtime = "runtime/dsp-review-fixes-20261216"
    New-Item -ItemType Directory -Force $Runtime | Out-Null
    if (Test-Path "$Runtime/$RunName") { throw "Runtime run already exists; choose a new RunName." }
    if (Test-Path "$Evidence/$RunName.log") { throw "Evidence run already exists; choose a new RunName." }
    $env:PYTHONUTF8 = "1"
    $env:AICLIP_DSP_FIX_EVIDENCE = "$Evidence/$RunName-records"
    & $Python -m pytest -q `
        tests/p3/test_du07_dsp_helpers.py `
        tests/p3/test_du07_dsp_normalize.py `
        tests/p3/test_du07_dsp_review_fixes.py `
        "$Evidence/test_reviewer_v2.py" `
        "--basetemp=$Runtime/$RunName" `
        "--junitxml=$Evidence/$RunName.xml" *> "$Evidence/$RunName.log"
    $Result = $LASTEXITCODE
    Get-Content "$Evidence/$RunName.log" -Tail 60
    exit $Result
}
finally {
    Set-Location $OldLocation
}
