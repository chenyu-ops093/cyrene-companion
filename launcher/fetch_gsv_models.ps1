# 下载 GPT-SoVITS 预训练模型（零样本推理必需）
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\Administrator\myagent\logs\voice_models.log'
New-Item -ItemType Directory -Force -Path 'C:\Users\Administrator\myagent\logs' | Out-Null
function Log($m) {
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $m"
    Write-Output $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

$py = 'D:\XilianVoice\venv\Scripts\python.exe'
$gsv = 'D:\XilianVoice\GPT-SoVITS'
$dst = Join-Path $gsv 'pretrained_models'
New-Item -ItemType Directory -Force -Path $dst | Out-Null

Log "==== 下载预训练模型 ===="
Log "目标目录: $dst"

$env:HF_HUB_ENABLE_HF_TRANSFER = '0'
# 国内如直连慢，可设 HF_ENDPOINT=https://hf-mirror.com
if (-not $env:HF_ENDPOINT) { $env:HF_ENDPOINT = 'https://huggingface.co' }
Log "HF_ENDPOINT=$($env:HF_ENDPOINT)"

Log "1/2 主模型（GPT + SoVITS + hubert + bert）"
& $py -c @"
import os
from huggingface_hub import snapshot_download
target = r'$dst'
print('开始下载 lj1995/GPT-SoVITS ...')
path = snapshot_download(
    repo_id='lj1995/GPT-SoVITS',
    local_dir=target,
    local_dir_use_symlinks=False,
    ignore_patterns=['*.zip', '*.png', '*.jpg'],
)
print('完成:', path)
"@ 2>&1 | ForEach-Object { Log "  $_" }

Log "2/2 检查下载结果"
Get-ChildItem $dst -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Length -gt 10MB } |
    ForEach-Object { Log ("   {0}  {1} MB" -f $_.Name, [math]::Round($_.Length/1MB,1)) }

$total = (Get-ChildItem $dst -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Sum Length).Sum
Log ("预训练模型总大小: {0} GB" -f [math]::Round($total/1GB,2))
Log "==== 完成 ===="
