# 分阶段装 GPT-SoVITS 依赖（绕开需要 MSVC 编译的包）
$ErrorActionPreference = "Continue"
$log = "C:\Users\Administrator\myagent\logs\voice_deps2.log"
function Log($m) {
    $line = "[$(Get-Date -Format "HH:mm:ss")] $m"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}
New-Item -ItemType Directory -Force -Path "C:\Users\Administrator\myagent\logs" | Out-Null

$py = "D:\XilianVoice\venv\Scripts\python.exe"
$gsv = "D:\XilianVoice\GPT-SoVITS"
$ffdir = "C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin"
$env:PATH = "$ffdir;$env:PATH"
$env:HF_ENDPOINT = "https://hf-mirror.com"
$env:UV_HTTP_TIMEOUT = "180"
$IDX = "https://pypi.tuna.tsinghua.edu.cn/simple"

function Install-Stage($name, [string[]]$pkgs) {
    Log "=== $name ==="
    $args = @("pip", "install", "--python", $py, "--index-url", $IDX) + $pkgs
    & uv @args 2>&1 | ForEach-Object {
        $s = "$_"
        if ($s -match "error|failed|No matching|Build") { Log "  ! $s" }
        elseif ($s -match "Installed|Downloading|Resolved|\+") { Log "  $s" }
    }
}

Log "==== 阶段 2（重试）：分阶段安装 ===="

Install-Stage "1 科学计算" @("numpy<2.0", "scipy", "numba", "tqdm", "soundfile", "PyYAML", "psutil", "chardet")
Install-Stage "2 机器学习" @("transformers>=4.51,<5", "peft<0.18.0", "torchmetrics<=1.5", "pytorch-lightning>=2.4", "tensorboard", "safetensors", "huggingface_hub", "modelscope")
Install-Stage "3 音频/ASR" @("librosa==0.10.2", "funasr>=1.3.7", "ctranslate2>=4.0,<5", "av>=11", "onnxruntime")
Install-Stage "4 中文处理" @("cn2an", "pypinyin", "g2p_en", "wordsegment", "split-lang", "fast_langdetect>=0.3.1", "jieba", "opencc-python-reimplemented", "ToJyutping", "ko_pron")
Install-Stage "5 Web 框架" @("gradio<5", "fastapi[standard]>=0.115.2", "pydantic<=2.10.6")
Install-Stage "6 训练辅助" @("rotary_embedding_torch", "x_transformers", "ffmpeg-python")
Install-Stage "7 日文（可能失败，不影响中文）" @("pyopenjtalk")

Log "=== 依赖检查 ==="
& $py -c @"
mods = ["torch","numpy","scipy","librosa","numba","gradio","funasr","transformers","onnxruntime","ctranslate2","av","modelscope","fastapi","pytorch_lightning","huggingface_hub","opencc","jieba","pypinyin","cn2an","g2p_en","sentencepiece","soundfile","ffmpeg"]
bad = []
for m in mods:
    try:
        __import__(m)
    except Exception as e:
        bad.append(f"{m}({str(e)[:30]})")
print("   缺失:", ", ".join(bad) if bad else "无 ✅")
"@ 2>&1 | ForEach-Object { Log "  $_" }

Log "==== 完成 ===="
