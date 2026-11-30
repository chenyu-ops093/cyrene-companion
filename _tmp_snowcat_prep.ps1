$ErrorActionPreference = 'Continue'
$proxy = 'http://127.0.0.1:10808'
$dir = 'D:\XilianQQ\SnowCat'
New-Item -ItemType Directory -Path $dir -Force | Out-Null
Set-Location $dir

Write-Host '== 1/2 克隆 SnowCat 源码（只要包和启动脚本）=='
$repo = Join-Path $dir 'SnowCatQQ'
if (-not (Test-Path $repo)) {
    $env:HTTP_PROXY = $proxy
    $env:HTTPS_PROXY = $proxy
    git -c http.proxy=$proxy -c https.proxy=$proxy clone --depth 1 https://github.com/DandanLLab/SnowCatQQ.git $repo
}
Write-Host ('   repo: ' + (Test-Path $repo))

Write-Host '== 2/2 把已装的 QQ 9.9.37 拷一份当便携（不动系统那份）=='
$src = 'C:\Program Files\Tencent\QQNT'
$dst = Join-Path $dir 'QQ.Portable'
if (-not (Test-Path (Join-Path $dst 'QQ.exe'))) {
    robocopy $src $dst /E /NFL /NDL /NJH /NJS /NP | Out-Null
}
Write-Host ('   portable: ' + (Test-Path (Join-Path $dst 'QQ.exe')))
$sz = (Get-ChildItem $dst -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
Write-Host ('   大小: ' + [math]::Round($sz / 1MB, 1) + ' MB')
Write-Host '== 完成 =='
