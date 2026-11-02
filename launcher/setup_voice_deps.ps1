# 续装 GPT-SoVITS 依赖（用 uv pip，不需要 venv 里有 pip）
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Administrator\myagent\logs\voice_deps.log'
New-Item -ItemType Directory -Force -Path 'C:\Users\Administrator\myagent\logs' | Out-Null
function Log($m) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $m"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

$py = 'D:\XilianVoice\venv\Scripts\python.exe'
$ffdir = 'C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin'
$env:PATH = "$ffdir;$env:PATH"

Log "==== 续装依赖 ===="
Log ("python: " + (& $py --version 2>&1))

# 1) 先用 uv pip 装 torch（CUDA 12.1，适配 GTX 1660 Ti）
Log "1/3 安装 torch + torchaudio (CUDA 12.1, 约 2.5GB)"
uv pip install --python $py torch torchaudio --index-url https://download.pytorch.org/whl/cu121 2>&1 | ForEach-Object { Log "  $_" }

Log "   验证 torch:"
& $py -c "import torch; print('torch', torch.__version__, '| cuda', torch.cuda.is_available(), '|', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')" 2>&1 | ForEach-Object { Log "   $_" }

# 2) 再装其余依赖
Log "2/3 安装其余依赖（requirements.txt）"
Push-Location 'D:\XilianVoice\GPT-SoVITS'
uv pip install --python $py -r requirements.txt 2>&1 | ForEach-Object { Log "  $_" }
Pop-Location

# 3) 验证关键包
Log "3/3 验证关键依赖"
& $py -c @"
mods = ['torch','torchaudio','numpy','scipy','librosa','numba','gradio','funasr','transformers','onnxruntime','ctranslate2','av','pyopenjtalk','modelscope','fastapi']
for m in mods:
    try:
        __import__(m)
        print('   OK  ', m)
    except Exception as e:
        print('   FAIL', m, str(e)[:60])
"@ 2>&1 | ForEach-Object { Log "   $_" }

Log "==== 第二阶段完成 ===="
