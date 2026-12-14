"""用训好的 RVC 模型把一首歌换成"她的声音"（一条命令跑完）。

流程：分离人声 → RVC 推理换音色 → 混回伴奏 → 导出 mp3

用法（拿到模型之后）：
    python voice_tools/rvc_sing.py --song "<歌曲路径>" --model "<项目目录>\\voice_models\\G_xxx.pth"

可选：
    --index   检索索引文件（提高相似度）
    --pitch   变调半音数（男声源 → 女声一般 +12；女声源一般 0）
    --steps   不用于 RVC（RVC 是单次前向，没有扩散步数）
"""

from __future__ import annotations

import os

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))   # 让本脚本能 import config（纯 stdlib，安全）
from config import voice_home, env  # noqa: E402

# RVC/demucs 安装在独立目录（XILIAN_SVC_HOME），不折叠进 XILIAN_VOICE_HOME
_svc_home = env("XILIAN_SVC_HOME")
if not _svc_home:
    print("没找到 RVC 环境。设置 XILIAN_SVC_HOME 指向 RVC/demucs 安装目录。")
    sys.exit(2)
SVC_ROOT = Path(_svc_home)
RVC = SVC_ROOT / "RVC"
SVC_VENV = SVC_ROOT / "venv_svc" / "Scripts" / "python.exe"

# RVC 推理用的 python 是语音环境（GPT-SoVITS）的 venv，走 voice_home() 三级回退
_VOICE_HOME = voice_home()
if _VOICE_HOME is None:
    print("没找到语音环境。设置 XILIAN_VOICE_HOME 指向 GPT-SoVITS 目录，"
          "或把环境放在仓库内 voice_env/。")
    sys.exit(2)
RVC_VENV = _VOICE_HOME / "venv" / "Scripts" / "python.exe"
FFMPEG_DIR = Path(
    os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Microsoft",
        "WinGet",
        "Packages",
        "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe",
        "ffmpeg-9.0.2-full_build",
        "bin",
    )
)
FFMPEG = FFMPEG_DIR / "ffmpeg.exe"


def log(msg: str) -> None:
    print(f"  {msg}", flush=True)


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None) -> int:
    import os

    full_env = os.environ.copy()
    full_env["PATH"] = f"{FFMPEG_DIR};" + full_env.get("PATH", "")
    if env:
        full_env.update(env)
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=full_env)
    return proc.returncode


def separate(song: Path, out_dir: Path) -> tuple[Path, Path]:
    """分离人声/伴奏（demucs）。已分离过就直接复用。"""
    vocals = out_dir / "htdemucs" / song.stem / "vocals.wav"
    inst = out_dir / "htdemucs" / song.stem / "no_vocals.wav"
    if vocals.is_file() and inst.is_file():
        log(f"复用已分离结果：{vocals.parent}")
        return vocals, inst

    out_dir.mkdir(parents=True, exist_ok=True)
    log("分离人声（demucs）…")
    code = run(
        [str(SVC_VENV), "-m", "demucs", "-n", "htdemucs", "--two-stems=vocals",
         "--device", "cuda", "-o", str(out_dir), str(song)],
        cwd=SVC_ROOT,
    )
    if code != 0 or not vocals.is_file():
        raise SystemExit("人声分离失败")
    return vocals, inst


def convert(vocals: Path, model: Path, index: Path | None, pitch: int, out_dir: Path) -> Path:
    """RVC 推理：人声 → 她的音色。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(RVC_VENV), "infer/cli.py",
        "--model", str(model),
        "--input", str(vocals),
        "--output", str(out_dir),
        "--pitch", str(pitch),
        "--f0-method", "rmvpe",
    ]
    if index and index.is_file():
        cmd += ["--index", str(index)]
    log(f"RVC 推理（pitch={pitch:+d}）…")
    code = run(cmd, cwd=RVC, env={"PYTHONPATH": str(RVC)})
    if code != 0:
        raise SystemExit("RVC 推理失败")

    made = sorted(out_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not made:
        raise SystemExit("RVC 没有输出文件")
    return made[0]


def mix(vocal: Path, inst: Path, out_wav: Path, vocal_gain: float = 1.0, inst_gain: float = 0.8) -> None:
    """人声 + 伴奏混音（复用项目 python 的 numpy/soundfile）。"""
    script = f"""
import subprocess, numpy as np, soundfile as sf
from pathlib import Path
SR = 44100
tmp = Path(r"{SVC_ROOT / '_vocal_44k.wav'}")
subprocess.run([r"{FFMPEG}", "-y", "-v", "error", "-i", r"{vocal}", "-ar", str(SR), "-ac", "1",
                "-c:a", "pcm_s16le", str(tmp)], check=True)
v, sr_v = sf.read(str(tmp), always_2d=True)
i, sr_i = sf.read(r"{inst}", always_2d=True)
v = v.mean(axis=1) if v.shape[1] > 1 else v[:, 0]
i = i.mean(axis=1) if i.shape[1] > 1 else i[:, 0]
n = max(len(v), len(i))
def pad(a):
    out = np.zeros(n, dtype=np.float32); out[:len(a)] = a; return out
mix = pad(v) * {vocal_gain} + pad(i) * {inst_gain}
peak = float(np.max(np.abs(mix))) or 1.0
if peak > 0.89:
    mix = mix * (0.89 / peak)
sf.write(r"{out_wav}", mix, SR, subtype="PCM_16")
print(f"  混音完成 峰值 {peak:.2f}")
"""
    code = run([sys.executable, "-c", script])
    if code != 0:
        raise SystemExit("混音失败")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--song", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--index", default="")
    ap.add_argument("--pitch", type=int, default=0, help="变调半音（男声源→+12）")
    ap.add_argument("--vocal-gain", type=float, default=1.0)
    ap.add_argument("--inst-gain", type=float, default=0.8)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    song = Path(args.song).expanduser().resolve()
    model = Path(args.model).expanduser().resolve()
    index = Path(args.index).expanduser().resolve() if args.index else None
    if not song.is_file():
        raise SystemExit(f"找不到歌曲：{song}")
    if not model.is_file():
        raise SystemExit(f"找不到模型：{model}")

    work = SVC_ROOT / "work" / song.stem
    log(f"歌曲：{song.name}")
    vocals, inst = separate(song, work / "stems")
    converted = convert(vocals, model, index, args.pitch, work / "converted")
    out_wav = work / "final.wav"
    mix(converted, inst, out_wav, args.vocal_gain, args.inst_gain)

    out_mp3 = Path(args.out) if args.out else PROJECT / "voice_ref" / f"{song.stem}_她的声音.mp3"
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    run([str(FFMPEG), "-y", "-v", "error", "-i", str(out_wav), "-b:a", "192k", str(out_mp3)])
    log(f"成品：{out_mp3}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
