# 云端训练 RVC（她的唱歌音色）· 傻瓜教程（已按实测修正）

> 目标：AutoDL 租 4090（约 1.6 元/小时），**20~30 分钟**训出她的唱歌音色模型。
> 训练期间**你自己的电脑可以关机**。
> 数据我已备好并上传打包：`D:\XilianSVC\cloud_train_cyrene32.zip`（126 MB）
> **数据里已经包含提取好的基频和特征**，所以云端**不需要再跑预处理/提取**，直接训练。

---

## 第 1 步：注册 + 租机器（5 分钟）

1. https://www.autodl.com/ → 注册 → 充值 10 元
2. 左侧「算力市场」→ 选 **RTX 4090**（3090 也行）→ 1 卡
3. **镜像**：`PyTorch` → `2.4.0` 或 `2.5.1` → **`cuda12.1`**
4. 创建并开机

---

## 第 2 步：传数据（3 分钟）

JupyterLab 左侧把 `cloud_train_cyrene32.zip` 拖进 `/root/autodl-tmp/`，然后终端：

```bash
cd /root/autodl-tmp
unzip -o cloud_train_cyrene32.zip     # 得到 cyrene32/
```

**确认一下**（应该各有 159 / 156 个文件）：

```bash
ls cyrene32/0_gt_wavs | wc -l
ls cyrene32/3_feature768 | wc -l
ls cyrene32/2a_f0 | wc -l
```

---

## 第 3 步：装 RVC + 训练（一条命令，20~30 分钟）

```bash
cd /root/autodl-tmp

# 1) 克隆 RVC（用主分支，和提取特征时用的版本一致）
git clone --depth 1 https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI.git RVC
cd RVC

# 2) 只装训练需要的包（torch 用镜像自带的，别重装！）
pip install -q "numpy<2" scipy librosa==0.10.2 soundfile faiss-cpu praat-parselmouth \
  tensorboard tensorboardX jieba pyworld "transformers>=4.49,<4.50" torchcrepe ffmpeg-python \
  scikit-learn matplotlib opencv-python-headless pydub resampy einops \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 3) 放数据（zip 里已经有 config.json 和 filelist.txt）
mkdir -p logs
cp -r /root/autodl-tmp/cyrene32 logs/

# 4) 下 32k 底模（只有这两个，不需要 hubert/rmvpe）
mkdir -p pretrained_v2
wget -q -P pretrained_v2 https://hf-mirror.com/lj1995/VoiceConversionWebUI/resolve/main/pretrained_v2/f0G32k.pth
wget -q -P pretrained_v2 https://hf-mirror.com/lj1995/VoiceConversionWebUI/resolve/main/pretrained_v2/f0D32k.pth

# 5) 训练！关键：必须用 -m 模块方式（直接 python train/train.py 会有循环导入报错）
PYTHONPATH=$PWD python -m train.train \
  -se 10 -te 200 -pg pretrained_v2/f0G32k.pth -pd pretrained_v2/f0D32k.pth \
  -g 0 -bs 8 -e cyrene32 -sr 32k -sw 10 -v v2 -f0 1 -l 1 -c 0
```

> 4090 上 bs=8 大约 **20~30 分钟**跑完 200 epoch。
> 看到 `save_every_weights` 输出、并且 `logs/cyrene32/weight/` 里有 `G_*.pth` 就成了。

---

## 第 4 步：把模型拿回来（2 分钟）

训练完，这些是要下载的：

```
RVC/logs/cyrene32/G_XXXX.pth           ← 主权重（几十 MB）
RVC/logs/cyrene32/D_XXXX.pth           ← 判别器（可以不拿）
RVC/logs/cyrene32/weight/*.pth         ← 如果存在，优先拿这个（已裁剪、可直接推理）
RVC/logs/cyrene32/added_*.index        ← 有的话一起拿（提高相似度）
```

终端打包下载更方便：

```bash
cd logs && zip -r cyrene32_out.zip cyrene32/G_*.pth cyrene32/weight cyrene32/*.index 2>/dev/null
```

到 JupyterLab 左侧找到 `cyrene32_out.zip` → 右键 Download。

**下载完在 AutoDL 控制台点「关机」**（不再计费）。

---

## 第 5 步：回来找我

把下载的文件放进：

```
C:\Users\Administrator\myagent\voice_models\
```

然后说一声，我这边会：
1. 用这个模型把《昔涟》换成她的声音（**本地推理只要 ~2GB 显存，笔记本够用**）
2. 跑一遍《昔涟》→ 分离人声 → 换音色 → 混回伴奏 → 给你 mp3
3. 顺便把这个音色接进语音按钮（可选）

---

## 费用

| 项目 | 用量 | 费用 |
|---|---|---|
| 4090 × 约 30 分钟 | 1.6 元/小时 | **≈ 1 元** |
| 存储 | < 1GB | 忽略 |

---

## 常见问题

| 现象 | 解决 |
|---|---|
| `pip install` 里 `fairseq` 报错 | 本教程**不需要 fairseq**（不跑提取），忽略即可 |
| `python train/train.py` 报循环导入 | 用 `PYTHONPATH=$PWD python -m train.train` |
| `config.json` 找不到 | 数据包里有，确认 `cyrene32/config.json` 存在 |
| `filelist.txt` 路径不对 | 包里的路径是 `logs/cyrene32/...` 相对路径，**必须在 RVC 仓库根目录**跑训练 |
| 训练很慢 | 换 4090；或把 `-te 200` 降到 `-te 120`（质量略降） |
