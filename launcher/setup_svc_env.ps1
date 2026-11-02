# 给 Seed-VC 建独立环境（不影响昔涟的 GPT-SoVITS 环境）
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Administrator\myagent\logs\svc_setup.log'
New-Item -ItemType Directory -Force -Path 'C:\Users\Administrator\myagent\logs' | Out-Null
function Log($m) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $m"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

$venv = 'D:\XilianSVC\venv_svc'
$py = "$venv\Scripts\python.exe"
$idx = 'https://pypi.tuna.tsinghua.edu.cn/simple'

Log "==== Seed-VC 环境 ===="

if (-not (Test-Path $py)) {
    Log "创建 venv（py3.10）"
    uv venv $venv --python 3.10 2>&1 | ForEach-Object { Log "  $_" }
}

Log "1) 复用已下载的 torch cu121 wheel（不重新下载）"
$torch = 'D:\XilianVoice\wheels\torch-2.5.1+cu121-cp310-cp310-win_amd64.whl'
$taudio = 'D:\XilianVoice\wheels\torchaudio-2.5.1+cu121-cp310-cp310-win_amd64.whl'
if ((Test-Path $torch) -and (Test-Path $taudio)) {
    uv pip install --python $py --index-url $idx $torch $taudio 2>&1 | ForEach-Object { Log "  $_" }
} else {
    Log "  ⚠️ 本地 wheel 不在，改从索引装"
    uv pip install --python $py --index-url $idx torch torchaudio 2>&1 | ForEach-Object { Log "  $_" }
}

Log "2) 装 Seed-VC 推理依赖（不含 gradio/modelscope/funasr 这些界面和 ASR 包）"
$pkgs = @(
    'numpy==1.26.4', 'scipy==1.13.1', 'librosa==0.10.2', 'huggingface-hub>=0.28.1',
    'munch==4.0.0', 'einops==0.8.0', 'descript-audio-codec==1.0.0', 'pydub==0.25.1',
    'resemblyzer', 'transformers==4.46.3', 'soundfile==0.12.1', 'hydra-core==1.3.2',
    'pyyaml', 'python-dotenv', 'accelerate', 'safetensors', 'omegaconf'
)
uv pip install --python $py --index-url $idx @pkgs 2>&1 | ForEach-Object { Log "  $_" }

Log "3) 验证"
& $py -c "import torch, librosa, transformers, descript; print('torch', torch.__version__, 'cuda', torch.cuda.is_available()); print('transformers', transformers.__version__); print('descript ok')" 2>&1 | ForEach-Object { Log "  $_" }
Log "==== 完成 ===="
