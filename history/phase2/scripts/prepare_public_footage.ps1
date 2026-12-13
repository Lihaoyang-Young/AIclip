# 从发布方公开文件重建第二阶段验收样例；在仓库根目录运行。
$ErrorActionPreference = 'Stop'
$root = 'samples/public-acceptance'
New-Item -ItemType Directory -Force "$root/S1", "$root/S2" | Out-Null

$sources = @(
    @{ Name = 'school-broll'; Asset = '2402/DOD_110150964'; Hash = '2910E8D499F47AEA37C1F48436327A6341A14825E6720B24866EAB13991C882F' }
    @{ Name = 'maxwell-broll'; Asset = '2503/DOD_110844926'; Hash = 'AF6ABE9A6A64A22AEEB54443C38BC33EE05156E4F970AAA70884381476A2E53F' }
    @{ Name = 'maxwell-interview'; Asset = '2503/DOD_110844941'; Hash = 'DB2E1EE6D02C3C378B2581CC40B9E457D67CCE216BA1CB68629F8BA869F73902' }
)

foreach ($source in $sources) {
    $path = "$root/$($source.Name).mp4"
    if (!(Test-Path -LiteralPath $path)) {
        $asset = Split-Path $source.Asset -Leaf
        curl.exe --fail --location --retry 2 --output "$path.partial" "https://d34w7g4gy10iej.cloudfront.net/video/$($source.Asset)/$asset.mp4"
        if ($LASTEXITCODE -ne 0) { throw "Download failed: $path" }
        if ((Get-FileHash "$path.partial").Hash -ne $source.Hash) { throw "Source checksum mismatch: $path.partial" }
        Move-Item -LiteralPath "$path.partial" -Destination $path
    }
    if ((Get-FileHash $path).Hash -ne $source.Hash) { throw "Source checksum mismatch: $path" }
}

$clips = @(
    @{ Source = 'school-broll'; Start = 90; Duration = 24; Name = 'S1/01-context' }
    @{ Source = 'school-broll'; Start = 221; Duration = 33; Name = 'S1/02-match' }
    @{ Source = 'school-broll'; Start = 274; Duration = 23; Name = 'S1/03-result' }
    @{ Source = 'maxwell-interview'; Start = 0; Duration = 36; Name = 'S2/01-interview' }
    @{ Source = 'maxwell-broll'; Start = 0; Duration = 22; Name = 'S2/02-venue' }
    @{ Source = 'maxwell-broll'; Start = 25; Duration = 23; Name = 'S2/03-pickup' }
)

foreach ($clip in $clips) {
    $path = "$root/$($clip.Name).mp4"
    if (!(Test-Path -LiteralPath $path)) {
        ffmpeg -nostdin -v error -y -ss $clip.Start -i "$root/$($clip.Source).mp4" -t $clip.Duration `
            -map 0:v:0 -map 0:a:0 -vf 'scale=1280:-2' -c:v libx264 -preset fast -crf 21 `
            -c:a aac -movflags +faststart "$path.partial.mp4"
        if ($LASTEXITCODE -ne 0) { throw "Could not prepare clip: $path" }
        Move-Item -LiteralPath "$path.partial.mp4" -Destination $path
    }
    $streams = ffprobe -v error -show_entries stream=codec_type -of csv=p=0 $path
    if ($LASTEXITCODE -ne 0 -or 'video' -notin $streams -or 'audio' -notin $streams) {
        throw "Clip needs both video and audio: $path"
    }
    Write-Output $path
}
