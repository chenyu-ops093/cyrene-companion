"""导出《昔涟 · 角色卡全集》——给**人**看和改的说明书。

和 export_cards.py 的区别
- export_cards.py：导出**检索卡**（向量库里那 22 张主题卡等），给模型检索用
- 本脚本：导出**六张"人设卡"**（写死在代码和文件里的那些）+ 怎么改的说明书，给人读、给人改

用法
    python export_character_cards.py

输出
    docs/角色卡全集.md

为什么用脚本而不是手写：那六张卡的原文分散在代码和文件里，**脚本抽出来才能保证一字不差**；
以后你改了卡，重跑一次这份文档就跟着更新，不会出现"文档和实际不一致"。
"""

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

import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "docs" / "角色卡全集.md"

# 卡 1/2 里的占位符 → 可读说明（导出的文档里不该出现裸变量名）
PLACEHOLDERS = {
    "{style_block}": "〔语气卡全文：见第 3 张 style.md〕",
    "{draft_block}": "〔草稿块：本次「决策」生成的事实来源，润色不许改它〕",
    "{history_str}": "〔最近 3 条对话〕",
    "{task}": "〔伙伴刚才说的话〕",
    "{obs_str}": "〔工具结果 JSON〕",
    "{sticker_rule}": "〔表情暗号清单：由 stickers 目录动态生成〕",
    "{tool_desc}": "〔工具清单：12 个工具的名字 + 说明 + 参数〕",
}


def read(name: str) -> str:
    path = BASE / name
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def line_of(text: str, index: int) -> int:
    return text[: max(0, index)].count("\n") + 1


def extract_system_card() -> tuple[str, str, int, int]:
    """卡 1：context_builder.py 里的 system_prompt_template。"""
    src_name = "context_builder.py"
    src = read(src_name)
    m = re.search(r'self\.system_prompt_template = """(.*?)"""', src, re.S)
    if not m:
        return src_name, "", 0, 0
    body = m.group(1)
    start = line_of(src, m.start(1)) + 1  # 三引号之后的第一行
    end = line_of(src, m.end(1))
    for k, v in PLACEHOLDERS.items():
        body = body.replace(k, v)
    return src_name, body.strip("\n"), start, end


def extract_polish_card() -> tuple[str, str, int, int]:
    """卡 2：agent.py 里 generate_xilian_reply 的润色提示词。"""
    src_name = "simple_agent/agent.py"
    src = read(src_name)
    marker = 'prompt = _now_line + f"""'
    i = src.find(marker)
    if i < 0:
        return src_name, "", 0, 0
    start_idx = i + len(marker)
    end_idx = src.find('"""', start_idx)
    if end_idx < 0:
        return src_name, "", 0, 0
    body = src[start_idx:end_idx]
    start = line_of(src, start_idx)
    end = line_of(src, end_idx)
    for k, v in PLACEHOLDERS.items():
        body = body.replace(k, v)
    return src_name, body.strip("\n"), start, end


def build_markdown() -> str:
    sys_name, sys_body, sys_start, sys_end = extract_system_card()
    pol_name, pol_body, pol_start, pol_end = extract_polish_card()
    style = read("style.md").strip("\n")
    lore_card = read("lore_card.txt").strip("\n")
    lore_self = read("lore_self.txt").strip("\n")
    principles = read("principles_core.txt").strip("\n")

    parts: list[str] = []
    add = parts.append

    add("# 昔涟 · 角色卡全集（可改版说明书）\n")
    add(
        f"> 导出于 {time.strftime('%Y-%m-%d %H:%M')} · 由 `python export_character_cards.py` 生成\n"
        ">\n"
        "> 这份文件做两件事：\n"
        "> 1. 把她的**六张人设卡**一字不差地摊开（每张都标了来源文件和行号）；\n"
        "> 2. 说明**怎么改、改完怎么生效、怎么验证**。\n"
        ">\n"
        "> 改完卡之后重跑一次这个脚本，文档会跟着更新，不会和实际脱节。\n"
    )

    # ---------------- 总览表 ----------------
    add("## 一、六张卡总览\n")
    add("| # | 卡 | 位置 | 规模 | 注入到哪一次调用 | 生效方式 |")
    add("|---|---|---|---|---|---|")
    add(
        f"| 1 | 主系统人设 | `{sys_name}:{sys_start}-{sys_end}` | {len(sys_body)} 字 "
        "| 决策（每一步） | **改代码 → 必须重启** |"
    )
    add(
        f"| 2 | 润色人设 | `{pol_name}:{pol_start}-{pol_end}` | {len(pol_body)} 字 "
        "| 润色 | **改代码 → 必须重启** |"
    )
    add(f"| 3 | 语气卡 | `style.md` | {len(style)} 字 | 决策 + 润色（最高优先级） | 改文件 → 下一句生效 |")
    add(f"| 4 | 浓缩世界观 | `lore_card.txt` | {len(lore_card)} 字 | 仅当关掉长期记忆时 | 改文件 → 下一句生效 |")
    add(f"| 5 | 她自己的底色 | `lore_self.txt` | {len(lore_self)} 字 | 决策 | 改文件 → 下一句生效 |")
    add(f"| 6 | 取舍原则 | `principles_core.txt` | {len(principles)} 字 | 决策 | 改文件 → 下一句生效 |")
    add("")

    # ---------------- 卡 1 ----------------
    add("---\n")
    add("## 二、第 1 张：主系统人设\n")
    add(
        f"**来源**：`{sys_name}` 第 {sys_start}–{sys_end} 行（`system_prompt_template`）\n"
        "**作用**：决定她“能看见什么、能不能动手、输出什么格式”。这是**决策**用的 prompt，"
        "工具循环的每一步都会重发一次。\n"
        "**改这里的风险**：中高。它和工具协议、事实边界绑在一起，改措辞容易顺手改坏协议。\n"
        "**注意**：这里出现 JSON 示例时必须写**双花括号** `{{...}}`（要过 `.format()`），"
        "写单个花括号会让 `{tool_desc}` 替换失败（有兜底但会变形）。\n"
    )
    add("```text")
    add(sys_body or "（没抽到，检查 context_builder.py 里的 system_prompt_template）")
    add("```\n")

    # ---------------- 卡 2 ----------------
    add("---\n")
    add("## 三、第 2 张：润色人设\n")
    add(
        f"**来源**：`{pol_name}` 第 {pol_start}–{pol_end} 行（`generate_xilian_reply` 里的 f-string）\n"
        "**作用**：决定她**怎么说**。只有这一层在执行时拿到“草稿”，所以这里反复强调"
        "“草稿即事实，不许改”。\n"
        "**为什么单独存在**：决策层要冷静、要输出 JSON；润色层要像人。混在一张卡里两者会互相干扰。\n"
    )
    add("```text")
    add(pol_body or "（没抽到，检查 agent.py 里的 prompt 段）")
    add("```\n")

    # ---------------- 卡 3 ----------------
    add("---\n")
    add("## 四、第 3 张：语气卡（`style.md`）\n")
    add(
        "**作用**：只管“别堆比喻、别写散文”。她原本的软和暖**全部保留**，这张卡是给文风踩刹车的。\n"
        "**怎么调**：直接改这个文件——下一句话就生效，**不用重启**"
        "（文件头那句“改完重启”是保守写法；实现里每轮按修改时间重读）。\n"
    )
    add("```markdown")
    add(style or "（style.md 不存在或为空）")
    add("```\n")

    # ---------------- 卡 4 ----------------
    add("---\n")
    add("## 五、第 4 张：浓缩世界观（`lore_card.txt`）\n")
    add(
        f"**作用**：关掉长期记忆（`XILIAN_LONG_TERM_MEMORY=0`）时的“替身”世界观，约 {len(lore_card)} 字。\n"
        "**提醒**：桌面版默认**开着**长期记忆，所以这张卡**平时不注入**——"
        "你在桌面上改它不会看到变化，它只服务于云端/小程序那套没有向量库的部署。\n"
    )
    add("```text")
    add(lore_card or "（lore_card.txt 不存在或为空）")
    add("```\n")

    # ---------------- 卡 5 ----------------
    add("---\n")
    add("## 六、第 5 张：她自己的底色（`lore_self.txt`）\n")
    add(
        "**作用**：回答“她为什么在这里”。这张卡**只给她自己看**，卡里明确要求她不要拿这个去跟伙伴讲"
        "（不要主动谈“我是程序”）。\n"
        "**改这里的效果**：她会更像“被养出来的”，而不是“被要求扮演的”。改这张最能改变她的味道。\n"
    )
    add("```text")
    add(lore_self or "（lore_self.txt 不存在或为空）")
    add("```\n")

    # ---------------- 卡 6 ----------------
    add("---\n")
    add("## 七、第 6 张：取舍原则（`principles_core.txt`）\n")
    add(
        "**作用**：她做判断时的排序（怎么安慰、要不要替人拍板、被要求做坏事怎么办、上网的分寸、"
        "政治话题怎么处理）。这张是“行为准则”，不是台词。\n"
        "**改这里的效果**：最直接地改变她的“性格选择”，而不只是语气。\n"
    )
    add("```text")
    add(principles or "（principles_core.txt 不存在或为空）")
    add("```\n")

    # ---------------- 检索卡 ----------------
    add("---\n")
    add("## 八、另外一类：检索卡（不在每轮注入里）\n")
    add(
        "这几张**不是**写进 prompt 的，而是先灌进向量库，靠“这一句聊到什么”去检索命中。"
        "所以**光改文件没用，必须重新入库**，否则库里还是旧快照。\n"
    )
    add("| 文件 | 是什么 | 入库脚本 | 落到哪个集合 |")
    add("|---|---|---|---|")
    add("| `lore_canon.md` | 22 张故事主题卡 | `python ingest_lore.py` | `xilian_lore` |")
    add("| `lore_lines.md` | 她的原台词 | `python ingest_lines.py` | `xilian_lines` |")
    add("| `lore_opinions.md` | 她对各种事的态度 | `python ingest_opinions.py` | `xilian_opinion` |")
    add("| `lore_digest_out.md` | 由上面几张压缩出的摘要 | `python lore_digest.py` | `xilian_recollection` |")
    add("| `xilian_lore.txt` | 设定原文（资料底本） | 人工整理后进上面几张 | — |")
    add(
        "\n想核对“两边是否一致”：跑 `python export_cards.py` 生成 `docs/她的卡片总览.md`，"
        "那是**向量库里真实存在的卡**；和本文件（写死在 prompt 里的卡）是两套东西。\n"
    )

    # ---------------- 说明书 ----------------
    add("---\n")
    add("## 九、怎么改（说明书）\n")

    add("### 9.1 三种生效方式（最容易踩的坑）\n")
    add("| 你改的是 | 生效方式 | 为什么 |")
    add("|---|---|---|")
    add(
        "| 第 1、2 张（在 `.py` 里） | **必须重启**：页面会弹“代码刚更新过”，点「立即重启」 | "
        "Python 的模块只 import 一次，改文件不会重新加载 |"
    )
    add(
        "| 第 3、4、5、6 张（独立文件） | **不用重启**，下一句就生效 | "
        "每轮拼 prompt 时都会重新读文件（`style.md` 按修改时间缓存） |"
    )
    add(
        "| 检索卡（`lore_*.md`） | **改完必须重新入库** | 向量库是快照，改文件不会自动同步 |"
    )
    add("")

    add("### 9.2 改完怎么验证\n")
    add("1. **最直接**：跟她说一句会触发这张卡的话，看语气/行为变没变；")
    add("2. **看有没有真的注入**：侧边栏「记忆状态」→ 检索一下，看命中的卡里有没有你新写的；")
    add("3. **跑自检**：`python selfcheck.py`（33 项，离线、不花钱），至少确认没改坏；")
    add("4. **看轨迹**：`trace.jsonl` 里那一轮的 `retrieval` 事件会记命中数。")
    add("")

    add("### 9.3 常见症状 → 该改哪张\n")
    add("| 症状 | 先改这张 | 具体动哪里 |")
    add("|---|---|---|")
    add("| 一句话堆三个比喻、像散文 | **第 3 张** `style.md` | “该去掉的”那几条 |")
    add("| 说话太干、像客服 | **第 3 张** `style.md` | “该保留的”那几条 |")
    add("| 总说“人家不记得了” | 第 6 张 第 9 条 + 第 1 张【事实边界】 | 把“记不清”换成“反问” |")
    add("| 编造翁法罗斯的细节 | 第 1 张【事实边界】+ 第 6 张 第 9 条 | 明确“没记住就说没记住” |")
    add("| 把你的喜好安到你头上 | 第 1 张【绝对事实】+【事实归属】 | 那句“粉色说的是你自己” |")
    add("| 该拒绝时不拒绝、替你做决定 | **第 6 张** | 第 5、7 条 |")
    add("| 讲不出故事深度 | `lore_canon.md` + 重新入库 | 补主题卡 |")
    add("| 她“活着”的感觉不够 | **第 5 张** `lore_self.txt` | “被养大的”那几句 |")
    add("")

    add("### 9.4 改卡的三条纪律\n")
    add(
        "1. **一次只改一张**，改完先聊三句再判断——同时改两张，你永远不知道是哪张起的作用；\n"
        "2. **不要删护栏**：第 1 张里的【事实边界】【表情包真的能送出去】、第 6 张的第 8、9、10 条，"
        "它们不是文风，是防止她跑偏的装置；\n"
        "3. **改之前留个备份**：`copy style.md style.md.bak`（或者用 git），改坏了能立刻退回来。\n"
    )

    add("### 9.5 一次完整的改卡流程（照着做）\n")
    add("```text")
    add("① 想清楚要改“味道”还是“行为”：")
    add("     味道（怎么说）→ 第 3 张 style.md")
    add("     行为（怎么选）→ 第 6 张 principles_core.txt")
    add("     记忆/世界观 → 检索卡（改完要入库）")
    add("② 只改一处，保存")
    add("③ 文件类的卡：直接跟她说话，看下一句；代码类的卡：点「立即重启」")
    add("④ 连说三句不同情绪的话，确认没改坏别的（高兴 / 难过 / 问事实）")
    add("⑤ 满意就 python export_character_cards.py 刷新这份文档")
    add("```\n")

    add("---\n")
    add("## 十、附：怎么重新生成\n")
    add("```powershell")
    add("cd C:\\Users\\Administrator\\myagent")
    add("python export_character_cards.py          # 刷新本文档")
    add("python docs/build_mobile_html.py docs/角色卡全集.md cards.html   # 刷新手机版")
    add("```")
    add("")

    return "\n".join(parts) + "\n"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build_markdown(), encoding="utf-8")
    print(f"已生成：{OUT}（{OUT.stat().st_size:,} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
