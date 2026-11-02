# 下载并安装 CUDA 版 torch（上海交大镜像，断点续传）
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Administrator\myagent\logs\voice_cuda.log'
function Log($m) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $m"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}
New-Item -ItemType Directory -Force -Path 'C:\Users\Administrator\myagent\logs' | Out-Null
New-Item -ItemType Directory -Force -Path 'D:\XilianVoice\wheels' | Out-Null

$base = 'https://mirror.sjtu.edu.cn/pytorch-wheels/cu121'
$files = @(
    @{ name = 'torch-2.5.1+cu121-cp310-cp310-win_amd64.whl'; out = 'D:\XilianVoice\wheels\torch-cu121.whl' },
    @{ name = 'torchaudio-2.5.1+cu121-cp310-cp310-win_amd64.whl'; out = 'D:\XilianVoice\wheels\torchaudio-cu121.whl' }
)

Log "==== 下载 CUDA 版 torch ===="
foreach ($f in $files) {
    $url = "$base/" + [uri]::EscapeDataString($f.name)
    # EscapeDataString 会把 + 编成 %2B，正是需要的
    Log "下载 $($f.name)"
    $exist = Test-Path $f.out
    if ($exist) { Log ("  已存在: {0} MB，尝试续传" -f [math]::Round((Get-Item $f.out).Length/1MB,1)) }
    & curl.exe -L -C - --retry 5 --retry-delay 3 --retry-max-time 7200 -o $f.out $url 2>&1 | Select-Object -Last 3 | ForEach-Object { Log "  $_" }
    if (Test-Path $f.out) {
        Log ("  完成: {0} MB" -f [math]::Round((Get-Item $f.out).Length/1MB,1))
    } else {
        Log "  下载失败"
    }
}

Log "安装本地 wheel"
$py = 'D:\XilianVoice\venv\Scripts\python.exe'
uv pip install --python $py --no-index --find-links 'D:\XilianVoice\wheels' 'D:\XilianVoice\wheels\torch-cu121.whl' 'D:\XilianVoice\wheels\torchaudio-cu121.whl' 2>&1 | ForEach-Object { Log "  $_" }

Log "验证 CUDA"
& $py -c "import torch; print('torch', torch.__version__, '| cuda', torch.cuda.is_available()); print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none')" 2>&1 | ForEach-Object { Log "  $_" }
Log "==== 完成 ===="
