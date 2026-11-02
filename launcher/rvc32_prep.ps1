# RVC 32k 全套准备：下载 32k 底模 → 预处理 → f0 → hubert → filelist
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Administrator\myagent\logs\rvc32_prep.log'
function Log($m) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $m"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}
New-Item -ItemType Directory -Force -Path 'C:\Users\Administrator\myagent\logs' | Out-Null

$RVC = 'D:\XilianSVC\RVC'
$PY = 'D:\XilianVoice\venv\Scripts\python.exe'
$EXP = "$RVC\logs\cyrene32"
$ffdir = 'C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin'
$env:PATH = "$ffdir;$env:PATH"
$env:PYTHONPATH = $RVC
$env:PYTORCH_CUDA_ALLOC_CONF = 'max_split_size_mb:128'

Log "==== RVC 32k 准备 ===="

# 1) 32k 底模
foreach ($f in 'f0G32k.pth', 'f0D32k.pth') {
    $target = "$RVC\pretrained_v2\$f"
    if (Test-Path $target) { Log "已存在 $f"; continue }
    Log "下载 $f"
    curl.exe -L -C - --retry 8 --retry-delay 2 -o $target "https://hf-mirror.com/lj1995/VoiceConversionWebUI/resolve/main/pretrained_v2/$f" 2>&1 |
        Select-Object -Last 1 | ForEach-Object { Log "  $_" }
}

New-Item -ItemType Directory -Force -Path $EXP | Out-Null

# 2) 预处理（32k）
Log "preprocess（32k）"
Push-Location $RVC
& $PY -m train.preprocess "$RVC\dataset\cyrene" 32000 6 $EXP True 3.7 2>&1 |
    Select-String -Pattern '完成|失败|成功' | Select-Object -Last 3 | ForEach-Object { Log "  $($_.Line.Trim())" }

# 3) f0
Log "extract_f0（rmvpe, gpu）"
& $PY -m train.dataset.extract_f0 cuda 1 0 0 $EXP True 2>&1 |
    Select-String -Pattern '完成|成功|失败' | Select-Object -Last 2 | ForEach-Object { Log "  $($_.Line.Trim())" }

# 4) hubert
Log "extract_hubert"
& $PY -m train.dataset.extract_hubert_feature cuda 1 0 $EXP v2 true 2>&1 |
    Select-String -Pattern '完成|成功|失败' | Select-Object -Last 2 | ForEach-Object { Log "  $($_.Line.Trim())" }
Pop-Location

# 5) 生成 filelist
Log "生成 filelist"
& $PY -c @"
from pathlib import Path
exp = Path(r'$EXP')
gt, f0, f0nsf, feat = exp/'0_gt_wavs', exp/'2a_f0', exp/'2b-f0nsf', exp/'3_feature768'
lines = []
for wav in sorted(gt.glob('*.wav')):
    s = wav.stem
    a, b, c = f0/f'{s}.wav.npy', f0nsf/f'{s}.wav.npy', feat/f'{s}.npy'
    if a.is_file() and b.is_file() and c.is_file():
        lines.append(f'{wav.as_posix()}|{c.as_posix()}|{a.as_posix()}|{b.as_posix()}|0')
(exp/'filelist.txt').write_text('\n'.join(lines)+'\n', encoding='utf-8')
print(f'  filelist {len(lines)} 行')
"@ 2>&1 | ForEach-Object { Log "  $_" }

# 6) 实验配置
Copy-Item "$RVC\configs\v2\32k.json" "$EXP\config.json" -Force
Log "config.json 已就位（32k）"

# 7) 统计
$dirs = '0_gt_wavs','1_16k_wavs','2a_f0','2b-f0nsf','3_feature768'
foreach ($d in $dirs) {
    $n = (Get-ChildItem "$EXP\$d" -File -ErrorAction SilentlyContinue).Count
    Log "  $d : $n"
}
Log "==== 准备完成 ===="
