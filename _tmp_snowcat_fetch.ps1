$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$proxy = 'http://127.0.0.1:10808'
$dir = 'D:\XilianQQ\SnowCat'
New-Item -ItemType Directory -Path $dir -Force | Out-Null
Set-Location $dir

Write-Host '== 1/3 下载 7zr（解包 QQ 安装包用）=='
$7z = Join-Path $dir '7zr.exe'
if (-not (Test-Path $7z)) {
    Invoke-WebRequest -Uri 'https://www.7-zip.org/a/7zr.exe' -OutFile $7z -Proxy $proxy -TimeoutSec 300
}
Write-Host ("   7zr: " + (Get-Item $7z).Length + " bytes")

Write-Host '== 2/3 下载官方 QQ 9.9.37 安装包（约 334MB）=='
$exe = Join-Path $dir 'QQ_9.9.37_261103_x64_01.exe'
if (-not (Test-Path $exe) -or (Get-Item $exe).Length -lt 100MB) {
    Invoke-WebRequest -Uri 'https://qqdl.gtimg.cn/qqfile/QQNTV2/9.9.37/release/a2ca1b61/QQ_9.9.37_261103_x64_01.exe' `
        -OutFile $exe -Proxy $proxy -TimeoutSec 3600 -UserAgent 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126'
}
Write-Host ("   QQ 安装包: " + [math]::Round((Get-Item $exe).Length / 1MB, 1) + " MB")

Write-Host '== 3/3 取 SnowCat 源码（只需要里面的 bundle + 启动脚本）=='
$repo = Join-Path $dir 'SnowCatQQ'
if (-not (Test-Path $repo)) {
    $env:HTTP_PROXY = $proxy
    $env:HTTPS_PROXY = $proxy
    git -c http.proxy=$proxy -c https.proxy=$proxy clone --depth 1 https://github.com/DandanLLab/SnowCatQQ.git $repo
}
Write-Host ("   仓库: " + (Test-Path $repo))

Write-Host '== 完成 =='
Get-ChildItem $dir | Select-Object -First 10 | ForEach-Object { Write-Host ('   ' + $_.Name) }
