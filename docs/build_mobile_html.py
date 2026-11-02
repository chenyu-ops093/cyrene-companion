"""把 docs 里的 Markdown 转成「手机上能直接看」的单文件 HTML。

为什么不用现成的 markdown 库：
- 这台机器没装 markdown / markdown2 / mistune，但 Streamlit 自带了 markdown-it-py（已经够用）；
- 生成的 HTML 不引用任何外链（无字体、无 CDN），断网、发到微信里打开都能正常显示。

用法：
    python docs/build_mobile_html.py                    # 默认转 docs/运行原理.md
    python docs/build_mobile_html.py docs/某个文件.md    # 转指定文件

输出：
    static/xl.html            → 手机浏览器打开 http://<电脑IP>:8501/app/static/xl.html
    docs/<同名>.html          → 同一个文件，方便直接发到手机

注意：Streamlit 启动时带了 --server.enableStaticServing true，
      所以 ./static 下的文件可以直接通过 /app/static/ 访问，不需要重启服务。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    from markdown_it import MarkdownIt
except ImportError:  # pragma: no cover
    sys.exit("缺少 markdown-it-py（Streamlit 自带；先 pip install markdown-it-py）")

BASE = Path(__file__).resolve().parent.parent
DEFAULT_SRC = BASE / "docs" / "运行原理.md"

# 生成锚点时要去掉的标点（与 GitHub 的 slug 规则尽量一致，这样 Markdown 里的目录链接能用）
_PUNCT = "。，、：；！？「」『』（）()【】《》“”‘’·—…,.!?:;\"'`*~"


def slug(text: str) -> str:
    text = (text or "").strip().lower()
    text = "".join(ch for ch in text if ch not in _PUNCT and ch != "　")
    text = re.sub(r"\s+", "-", text)
    return text.strip("-")


TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#ff9ec4">
<title>__TITLE__</title>
<style>
  :root {
    --fg: #23232b; --bg: #fdfafb; --muted: #6b6b78; --line: #ead9e2;
    --accent: #d6437f; --code-bg: #f6f1f4; --card: #fff;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --fg: #e9e6ea; --bg: #16151a; --muted: #a09aa6; --line: #33303a;
      --accent: #ff9ec4; --code-bg: #221f27; --card: #1c1a21;
    }
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; }
  body {
    margin: 0; padding: 18px 16px 96px;
    background: var(--bg); color: var(--fg);
    font: 17px/1.78 -apple-system, BlinkMacSystemFont, "PingFang SC",
          "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
    word-wrap: break-word;
  }
  main { max-width: 760px; margin: 0 auto; }
  h1, h2, h3, h4 { line-height: 1.35; margin: 1.6em 0 .6em; }
  h1 { font-size: 1.55em; margin-top: .2em; }
  h2 { font-size: 1.28em; padding-left: 10px; border-left: 4px solid var(--accent); }
  h3 { font-size: 1.1em; color: var(--accent); }
  h4 { font-size: 1em; }
  p, li { margin: .55em 0; }
  a { color: var(--accent); text-decoration: none; }
  ul, ol { padding-left: 1.35em; }
  hr { border: 0; border-top: 1px solid var(--line); margin: 2em 0; }
  blockquote {
    margin: 1em 0; padding: .7em 1em; color: var(--muted);
    background: var(--card); border-left: 3px solid var(--line); border-radius: 8px;
  }
  blockquote p { margin: .3em 0; }
  code {
    font-family: ui-monospace, "Cascadia Mono", Consolas, monospace;
    font-size: .88em; background: var(--code-bg); padding: .12em .35em; border-radius: 4px;
  }
  pre {
    background: var(--code-bg); padding: 12px 14px; border-radius: 10px;
    overflow-x: auto; font-size: 13px; line-height: 1.6; -webkit-overflow-scrolling: touch;
  }
  pre code { background: none; padding: 0; font-size: inherit; white-space: pre; }
  /* 表格：手机上允许横向滑动，别把页面撑破 */
  .tw { overflow-x: auto; -webkit-overflow-scrolling: touch; margin: 1em 0; }
  table { border-collapse: collapse; width: 100%; font-size: .92em; }
  th, td { border: 1px solid var(--line); padding: 8px 10px; text-align: left; vertical-align: top; }
  th { background: var(--code-bg); white-space: nowrap; }
  img { max-width: 100%; height: auto; }
  #totop {
    position: fixed; right: 14px;
    bottom: calc(18px + env(safe-area-inset-bottom));
    width: 44px; height: 44px; border-radius: 50%; border: 1px solid var(--line);
    background: var(--card); color: var(--accent); font-size: 19px; line-height: 42px;
    text-align: center; text-decoration: none; box-shadow: 0 4px 14px rgba(0,0,0,.12);
  }
</style>
</head>
<body>
<main>
__BODY__
</main>
<a id="totop" href="#top" aria-label="回到顶部">↑</a>
<script>
  document.body.id = "top";
  var t = document.getElementById("totop");
  t.style.display = "none";
  addEventListener("scroll", function () {
    t.style.display = scrollY > 600 ? "block" : "none";
  }, { passive: true });
</script>
</body>
</html>
"""


def build(src: Path, out_name: str = "xl.html") -> list[Path]:
    md_text = src.read_text(encoding="utf-8")
    # 注意：不能用 gfm-like 预设 —— 它会打开 linkify，而 linkify-it-py 没装。
    # commonmark + 单独开 table / strikethrough 就够了，且完全不依赖额外的包。
    md = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    tokens = md.parse(md_text)

    # 给标题加锚点 id（GitHub 风格），让文内的目录链接能跳
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open" and i + 1 < len(tokens):
            tok.attrSet("id", slug(tokens[i + 1].content))

    body = md.renderer.render(tokens, md.options, {})
    body = body.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")

    title = src.stem
    m = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
    if m:
        title = re.sub(r"<[^>]+>", "", m.group(1)).strip() or title

    page = TEMPLATE.replace("__TITLE__", title).replace("__BODY__", body)

    out_static = BASE / "static" / out_name
    out_docs = src.with_suffix(".html")
    out_static.parent.mkdir(parents=True, exist_ok=True)
    out_static.write_text(page, encoding="utf-8")
    out_docs.write_text(page, encoding="utf-8")
    return [out_static, out_docs]


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    if not src.is_file():
        print(f"找不到源文件：{src}")
        return 1
    out_name = sys.argv[2] if len(sys.argv) > 2 else "xl.html"
    outs = build(src, out_name)
    for path in outs:
        print(f"已生成：{path}（{path.stat().st_size:,} 字节）")
    print(f"\n手机上打开：http://<电脑的局域网IP>:8501/app/static/{out_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
