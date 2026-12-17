param(
    [ValidateSet('campus-s1','campus-s2','talk','basketball')]
    [string[]]$Scenes = @('campus-s1','campus-s2','talk','basketball'),
    [string]$InputRoot = (Join-Path (Split-Path $PSScriptRoot -Parent) '..\du10-inputs'),
    [switch]$ContinueOnContentFailure,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot
$InputRoot = (Resolve-Path -LiteralPath $InputRoot).Path
Set-Location -LiteralPath $repoRoot
$python = Join-Path $repoRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw '缺少项目 .venv，请先按 README 安装依赖。' }
$ffmpeg = 'D:\AIclip\.wp02-tools\ffmpeg-8.1.2-essentials_build\bin'
if (Test-Path -LiteralPath $ffmpeg) { $env:PATH = $ffmpeg + ';' + $env:PATH }
$env:PYTHONIOENCODING = 'utf-8'
$runRoot = Join-Path $repoRoot ('outputs\du10-real-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ'))
$snapshot = Join-Path $runRoot 'inputs'
& $python scripts\du10_freeze_inputs.py $InputRoot $snapshot @Scenes
if ($LASTEXITCODE -ne 0) { throw '输入预检失败，未调用模型。' }
Write-Host "输入快照：$snapshot"
if ($CheckOnly) { return }
Write-Host "真实 Provider 验收（会产生模型调用费用），结果保存在 $runRoot"
$failedScenes = @()
foreach ($scene in $Scenes) {
    $manifest = Join-Path $snapshot "$scene.json"
    if (!(Test-Path -LiteralPath $manifest)) { throw "缺少已冻结素材清单：$manifest" }
    & $python scripts\du10_real_acceptance.py --manifest $manifest --env-file .env --output (Join-Path $runRoot $scene)
    if ($LASTEXITCODE -ne 0) {
        $resultFile = Join-Path (Join-Path $runRoot $scene) 'result.json'
        if ($ContinueOnContentFailure -and (Test-Path -LiteralPath $resultFile)) {
            $result = Get-Content -LiteralPath $resultFile -Raw -Encoding UTF8 | ConvertFrom-Json
            $contentFailure = $result.error_type -eq 'ValueError' -and $result.stage -in @('matching_gaps','annotation_check','pickup_check')
            $schemaFailure = $result.provider_error -eq 'matching_provider_failed' -and
                $result.stage -in @('matching','pickup') -and @($result.cause_types)[0] -eq 'ValidationError'
            if ($result.status -eq 'failed' -and ($contentFailure -or $schemaFailure)) {
                $failedScenes += $scene
                Write-Warning "场景 $scene 内容验收失败，保留证据并继续其他场景，不重试。"
                continue
            }
        }
        throw "场景 $scene 验收失败，证据已保留在 $runRoot；未自动重试。"
    }
}
if ($failedScenes.Count -gt 0) {
    throw "未通过内容验收：$($failedScenes -join ', ')。证据已保留在 $runRoot。"
}
Write-Host '技术脚本完成，仍需原片/成片内容复核，尚未签署 HC-10。'
