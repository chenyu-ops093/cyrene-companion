"""生成聊天头像的"小图"（static/avatar_user.png / static/avatar_ai.png）。

为什么要单独做小图
------------------
Streamlit 的 `st.chat_message(avatar=<本地文件路径>)` 会在**每次重跑**时把图片
重新读一遍、重新编码一遍（image_to_url）。而且 `user.png` 其实是 1080×1237 的
JPEG 改了后缀，Streamlit 会把它解码再编码成 PNG —— 实测 13ms/条消息，
一屏 60 条消息光头像就要 ~0.8 秒，页面就显得"卡"。

把它们做成 160×160 的小 PNG，放进 static/，再用 `/app/static/...` 直链：
服务端零开销，浏览器自己缓存。

什么时候跑
    换头像之后手动跑一次：python launcher/make_chat_avatars.py
    幂等：源文件没变就不重写（看 mtime）。
"""

from __future__ import annotations

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATIC = BASE / "static"
SIZE = 160

# user.png：整体构图（半身），32px 圆头像里要能看见脸 → 取上半部分的正方形
JOBS = [
    # (源文件, 输出文件, 裁剪框 None=整图, 质量说明)
    ("user.png", "avatar_user.png", (190, 120, 890, 820)),
    ("xilian_avatar.png", "avatar_ai.png", None),
]


def _newer(src: Path, dst: Path) -> bool:
    try:
        return dst.is_file() and dst.stat().st_mtime >= src.stat().st_mtime
    except OSError:
        return False


def build_one(src: Path, dst: Path, box) -> bool:
    from PIL import Image

    if _newer(src, dst):
        print(f"  跳过 {dst.name}（已是最新）")
        return False
    with Image.open(src) as im:
        im = im.convert("RGBA")
        if box:
            # 裁剪框按原图比例给，换图时不用改代码
            w, h = im.size
            if (w, h) != (1080, 1237):
                scale_x, scale_y = w / 1080, h / 1237
                box = (
                    round(box[0] * scale_x),
                    round(box[1] * scale_y),
                    round(box[2] * scale_x),
                    round(box[3] * scale_y),
                )
            im = im.crop(box)
        im = im.resize((SIZE, SIZE), Image.LANCZOS)
        # 头像都是圆角裁切显示，保留一点透明边没意义 → 铺白底再存 RGB，PNG 更小
        if im.mode == "RGBA":
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[-1])
            im = bg
        im.save(dst, format="PNG", optimize=True)
    print(f"  写出 {dst.name}（{dst.stat().st_size // 1024} KB）")
    return True


def main() -> int:
    STATIC.mkdir(parents=True, exist_ok=True)
    changed = 0
    for src_name, dst_name, box in JOBS:
        src = BASE / src_name
        if not src.is_file():
            print(f"  缺少 {src_name}，跳过")
            continue
        changed += int(build_one(src, STATIC / dst_name, box))
    print(f"完成：更新了 {changed} 张")
    return 0


if __name__ == "__main__":
    sys.exit(main())
