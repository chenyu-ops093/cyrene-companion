# 装 GPT-SoVITS 剩余依赖 + 下载预训练模型（全部国内源）
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Administrator\myagent\logs\voice_deps.log'
New-Item -ItemType Directory -Force -Path 'C:\Users\Administrator\myagent\logs' | Out-Null
function Log($m) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $m"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

$py = 'D:\XilianVoice\venv\Scripts\python.exe'
$gsv = 'D:\XilianVoice\GPT-SoVITS'
$ffdir = 'C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin'
$env:PATH = "$ffdir;$env:PATH"
$env:HF_ENDPOINT = 'https://hf-mirror.com'      # HuggingFace 走国内镜像
$env:UV_HTTP_TIMEOUT = '180'

Log "==== 阶段 2：依赖 + 模型 ===="
Log "torch 现状:"
& $py -c "import torch; print('   torch', torch.__version__, 'cuda', torch.cuda.is_available())" 2>&1 | ForEach-Object { Log "  $_" }

# 1) 其余依赖（清华源，很快）
Log "1/3 安装 requirements（清华源）"
Push-Location $gsv
uv pip install --python $py -r requirements.txt --index-url https://pypi.tuna.tsinghua.edu.cn/simple 2>&1 | ForEach-Object { Log "  $_" }
Pop-Location

Log "   依赖检查:"
& $py -c @"
mods = ['torch','torchaudio','numpy','scipy','librosa','numba','gradio','funasr','transformers','onnxruntime','ctranslate2','av','pyopenjtalk','modelscope','fastapi','pytorch_lightning']
bad = []
for m in mods:
    try:
        __import__(m)
    except Exception as e:
        bad.append(f'{m}:{str(e)[:40]}')
print('   缺失:', bad if bad else '无')
"@ 2>&1 | ForEach-Object { Log "  $_" }

# 2) 预训练模型（hf-mirror）
Log "2/3 下载预训练模型（hf-mirror）"
$dst = Join-Path $gsv 'pretrained_models'
New-Item -ItemType Directory -Force -Path $dst | Out-Null
& $py -c @"
import os
os.environ['HF_ENDPOINT'] = 'https://hf-mirror.com'
from huggingface_hub import snapshot_download
print('   repo: lj1995/GPT-SoVITS')
p = snapshot_download(repo_id='lj1995/GPT-SoVITS', local_dir=r'$dst',
                      local_dir_use_symlinks=False, max_workers=4)
print('   完成:', p)
"@ 2>&1 | ForEach-Object { Log "  $_" }

Log "3/3 检查模型文件"
Get-ChildItem $dst -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Length -gt 5MB } |
    Sort-Object Length -Descending |
    ForEach-Object { Log ("   {0}  {1} MB" -f $_.Name, [math]::Round($_.Length/1MB,1)) }
$total = (Get-ChildItem $dst -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Sum Length).Sum
Log ("   模型总大小: {0} GB" -f [math]::Round($total/1GB,2))
Log "==== 阶段 2 完成 ===="
