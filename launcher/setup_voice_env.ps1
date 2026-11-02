# 后台准备语音训练环境（GPT-SoVITS）
# 放 D 盘（可用 265GB）。全部输出写进 logs/voice_setup.log

$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Administrator\myagent\logs\voice_setup.log'
New-Item -ItemType Directory -Force -Path 'C:\Users\Administrator\myagent\logs' | Out-Null
$root = 'D:\XilianVoice'
New-Item -ItemType Directory -Force -Path $root | Out-Null

function Log($msg) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $msg"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

Log "==== 开始准备语音环境 ===="

# 1) ffmpeg（GPT-SoVITS 切片要用）
Log "1/5 检查 ffmpeg"
$ff = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ff) {
    Log "未找到 ffmpeg，尝试 winget 安装"
    $wg = Get-Command winget -ErrorAction SilentlyContinue
    if ($wg) {
        winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements --silent 2>&1 | ForEach-Object { Log "  $_" }
    } else {
        Log "没有 winget，改用直接下载"
        $zip = Join-Path $root 'ffmpeg.zip'
        try {
            Invoke-WebRequest -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile $zip -TimeoutSec 600 -UseBasicParsing
            Expand-Archive -Path $zip -DestinationPath $root -Force
            $bin = Get-ChildItem -Path $root -Recurse -Filter ffmpeg.exe | Select-Object -First 1
            if ($bin) { Log "ffmpeg 解压到: $($bin.Directory.FullName)" }
        } catch {
            Log "ffmpeg 下载失败: $($_.Exception.Message)"
        }
    }
} else {
    Log "已有 ffmpeg: $($ff.Source)"
}

# 2) Python 3.10（GPT-SoVITS 要求 3.9~3.10，本机是 3.13）
Log "2/5 安装 Python 3.10（uv）"
uv python install 3.10 2>&1 | ForEach-Object { Log "  $_" }

Log "3/5 创建虚拟环境"
uv venv "$root\venv" --python 3.10 2>&1 | ForEach-Object { Log "  $_" }
$py = "$root\venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Log "虚拟环境创建失败，退出"; exit 1 }
Log "虚拟环境 python: $($py -replace '.*','')"
& $py -m pip install -U pip setuptools wheel 2>&1 | ForEach-Object { Log "  $_" }

# 4) 克隆 GPT-SoVITS
Log "4/5 克隆 GPT-SoVITS"
if (-not (Test-Path "$root\GPT-SoVITS\requirements.txt")) {
    git clone --depth 1 https://github.com/RVC-Boss/GPT-SoVITS.git "$root\GPT-SoVITS" 2>&1 | ForEach-Object { Log "  $_" }
} else {
    Log "已存在，跳过克隆"
}

# 5) 安装依赖（torch 走 CUDA 12.1 wheel，1660 Ti 支持）
Log "5/5 安装依赖（这一步最久，torch 约 2.5GB）"
Push-Location "$root\GPT-SoVITS"
& $py -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121 2>&1 | ForEach-Object { Log "  $_" }
& $py -m pip install -r requirements.txt 2>&1 | ForEach-Object { Log "  $_" }
Pop-Location

Log "==== 依赖安装结束，检查结果 ===="
& $py -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())" 2>&1 | ForEach-Object { Log "  $_" }
Log "==== 完成 ===="
