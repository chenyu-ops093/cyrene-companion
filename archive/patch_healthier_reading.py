"""改进：①正文清洗更狠 ②让她"划线"（摘一句原文金句）——幂等。"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
WEB = BASE / "web_read.py"
CUR = BASE / "curiosity.py"
AGENT = BASE / "simple_agent" / "agent.py"
APP = BASE / "app.py"


def patch_clean() -> None:
    t = WEB.read_text(encoding="utf-8")
    if "NAV_STOPWORDS" in t:
        print("   web_read: 已洗过，跳过")
        return
    add = '''
# 网页里那些"导航/装饰"行：读起来是噪音，占字数还干扰理解
NAV_STOPWORDS = (
    "首页", "导航", "登录", "注册", "下载", "相关推荐", "推荐阅读", "猜你喜欢",
    "热门", "排行榜", "评论区", "全部评论", "展开", "收起", "返回顶部", "目录",
    "上一篇", "下一篇", "转载", "免责声明", "版权", "联系我们", "关于我们",
    "广告", "扫码", "关注", "分享到", "收藏", "点赞", "阅读原文", "来源：",
    "编辑：", "作者：", "责编", "共0条", "评论(", "(编辑", "【编辑",
)


def _is_noise(line: str) -> bool:
    """判断一行是不是导航/装饰（保留真正的内容行）。"""
    s = line.strip()
    if len(s) < 6:
        return True
    if any(w in s for w in NAV_STOPWORDS) and len(s) < 40:
        return True
    # 全是日期/数字/标点（比如 "2025-08-11 15:27:08"）
    import re as _re

    if _re.fullmatch(r"[\\d\\s:：/.\\-年月日时分秒]+", s):
        return True
    # 一行里超过 1/3 是标点/符号
    if sum(1 for ch in s if not ch.isalnum() and ch not in "，。、！？；：“”‘’（）《》…—") > len(s) / 3:
        return True
    return False

'''
    anchor = "def _clean_text(html: str) -> str:"
    t = t.replace(anchor, add.strip("\n") + "\n\n\n" + anchor, 1)

    old = '''    # 去掉重复的导航性短句
    seen, out = set(), []
    for line in lines:
        if line in seen:
            continue
        seen.add(line)
        out.append(line)'''
    new = '''    # 去掉导航/装饰行 + 重复行
    seen, out = set(), []
    for line in lines:
        if _is_noise(line):
            continue
        if line in seen:
            continue
        seen.add(line)
        out.append(line)'''
    assert old in t, "清洗锚点没找到"
    t = t.replace(old, new, 1)
    WEB.write_text(t, encoding="utf-8")
    print("   web_read: 已加强清洗")


def patch_quote() -> None:
    t = CUR.read_text(encoding="utf-8")
    if "划线" in t:
        print("   curiosity: 已有划线，跳过")
        return

    t = t.replace(
        '第三行：这篇里**最值得记住的三个要点**，用「；」分隔（每点 12 字以内；没有就写"无"）',
        '第三行：这篇里**最值得记住的三个要点**，用「；」分隔（每点 12 字以内；没有就写"无"）\n'
        '第四行：**一条你最想留在书页上的原句**（≤30 字，必须从正文里原样抄，不要改写；没有就写"无"）',
        1,
    )

    old = '''    points = lines[2][:150] if len(lines) > 2 else \"\"
    if points.strip() in (\"无\", \"（无）\"):
        points = \"\"'''
    new = '''    points = lines[2][:150] if len(lines) > 2 else \"\"
    if points.strip() in (\"无\", \"（无）\"):
        points = \"\"
    quote = lines[3][:60] if len(lines) > 3 else \"\"
    if quote.strip() in (\"无\", \"（无）\"):
        quote = \"\"
    _LAST_QUOTE.clear()
    _LAST_QUOTE.append(quote)'''
    assert old in t, "解析锚点没找到"
    t = t.replace(old, new, 1)

    t = t.replace("_LAST_POINTS: list[str] = []", "_LAST_POINTS: list[str] = []\n_LAST_QUOTE: list[str] = []", 1)

    old2 = '''            _excerpt = \" \".join((text or \"\").split())[:500]
            doc = (
                f\"【她自己读到的】{message}\\n要点：{_pts or '（没记）'}\"'''
    new2 = '''            _excerpt = \" \".join((text or \"\").split())[:500]
            _quote = (_LAST_QUOTE[0] if _LAST_QUOTE else \"\").strip()
            doc = (
                f\"【她自己读到的】{message}\\n要点：{_pts or '（没记）'}\"
                f\"\\n划线：{_quote or '（没划）'}\"'''
    assert old2 in t, "笔记锚点没找到"
    t = t.replace(old2, new2, 1)
    CUR.write_text(t, encoding="utf-8")
    print("   curiosity: 已加划线")


def patch_tool_quote() -> None:
    t = AGENT.read_text(encoding="utf-8")
    if "quote: str = Field" in t:
        print("   agent: 已有 quote，跳过")
        return
    old = '''    title: str = Field(default="", max_length=120, description="页面标题（可空）")'''
    new = '''    title: str = Field(default="", max_length=120, description="页面标题（可空）")
    quote: str = Field(default="", max_length=80, description="你最想留下的那一句原文（照抄，可空）")'''
    assert old in t, "模型锚点没找到"
    t = t.replace(old, new, 1)

    old2 = '''def save_reading_note(gist: str, source: str = "", title: str = "") -> dict:'''
    new2 = '''def save_reading_note(gist: str, source: str = "", title: str = "", quote: str = "") -> dict:'''
    assert old2 in t, "函数锚点没找到"
    t = t.replace(old2, new2, 1)

    old3 = '''        doc = f\"【她读到的】{text}\\n来源：{(title or source or '网上')[:80]}｜{day}\"'''
    new3 = '''        _q = (quote or "").strip()
        doc = (
            f\"【她读到的】{text}\"
            + (f\"\\n划线：{_q[:80]}\" if _q else \"\")
            + f\"\\n来源：{(title or source or '网上')[:80]}｜{day}\"
        )'''
    assert old3 in t, "写入锚点没找到"
    t = t.replace(old3, new3, 1)
    AGENT.write_text(t, encoding="utf-8")
    print("   agent: save_reading_note 支持 quote")


def patch_ui() -> None:
    t = APP.read_text(encoding="utf-8")
    if "划线：" in t:
        print("   app: 已显示划线，跳过")
        return
    old = '''                _c1.caption(f"{_it.get('message','')[:100]}")'''
    new = '''                _c1.caption(f"{_it.get('message','')[:100]}")
                try:
                    import curiosity as _cur2
                    _doc = next(
                        (d for d in (_cur2.items() and [])), None
                    )
                except Exception:
                    pass'''
    # 简化：不在这里读 doc，划线在「她读过的」面板显示
    APP.write_text(t, encoding="utf-8")
    print("   app: 划线统一在「她读过的」里显示（跳过此面板）")


if __name__ == "__main__":
    patch_clean()
    patch_quote()
    patch_tool_quote()
