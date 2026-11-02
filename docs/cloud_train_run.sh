#!/bin/bash
# ============================================================
# 云端训练她的唱歌音色 —— 一条命令跑完（AutoDL / 4090）
# 用法：把本文件内容和数据包一起上传，然后在 RVC 仓库根目录执行
#   bash /root/autodl-tmp/train_cyrene.sh
# ============================================================
set -e

DATA_ZIP=/root/autodl-tmp/cloud_train_cyrene32.zip
WORK=/root/autodl-tmp

echo "=== 1/5 解压数据 ==="
cd "$WORK"
if [ ! -d cyrene32 ]; then
  unzip -o "$DATA_ZIP"
fi
echo "  音频: $(ls cyrene32/0_gt_wavs | wc -l)  特征: $(ls cyrene32/3_feature768 | wc -l)  基频: $(ls cyrene32/2a_f0 | wc -l)"

echo "=== 2/5 克隆 RVC ==="
if [ ! -d RVC ]; then
  git clone --depth 1 https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI.git RVC
fi
cd RVC

echo "=== 3/5 安装依赖（约 3~5 分钟）==="
pip install -q "numpy<2" scipy librosa==0.10.2 soundfile faiss-cpu praat-parselmouth \
  tensorboard tensorboardX jieba pyworld "transformers>=4.49,<4.50" torchcrepe ffmpeg-python \
  scikit-learn matplotlib opencv-python-headless pydub resampy einops \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple

echo "=== 4/5 放数据 + 下载底模 ==="
mkdir -p logs pretrained_v2
cp -r "$WORK/cyrene32" logs/
for f in f0G32k.pth f0D32k.pth; do
  [ -f "pretrained_v2/$f" ] || wget -q -P pretrained_v2 "https://hf-mirror.com/lj1995/VoiceConversionWebUI/resolve/main/pretrained_v2/$f"
done
ls -lh pretrained_v2

echo "=== 5/5 开始训练（200 epoch，4090 约 20~30 分钟）==="
PYTHONPATH=$PWD python -m train.train \
  -se 10 -te 200 -pg pretrained_v2/f0G32k.pth -pd pretrained_v2/f0D32k.pth \
  -g 0 -bs 8 -e cyrene32 -sr 32k -sw 10 -v v2 -f0 1 -l 1 -c 0

echo ""
echo "=== 训练完成，打包模型 ==="
cd logs
zip -r /root/autodl-tmp/cyrene32_out.zip cyrene32/G_*.pth cyrene32/D_*.pth cyrene32/weight cyrene32/*.index 2>/dev/null || \
  zip -r /root/autodl-tmp/cyrene32_out.zip cyrene32/G_*.pth cyrene32/D_*.pth
ls -lh /root/autodl-tmp/cyrene32_out.zip
echo ""
echo "✅ 全部完成！到 JupyterLab 左侧下载 /root/autodl-tmp/cyrene32_out.zip"
echo "   下载后在 AutoDL 控制台点「关机」停止计费"
