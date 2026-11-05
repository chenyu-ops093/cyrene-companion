# -*- coding: utf-8 -*-
"""生成《昔涟 · 项目全景手册》：一份 Markdown + 一份 DOCX。"""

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

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BASE = Path(__file__).resolve().parents[1]
MD_OUT = BASE / "docs" / "项目全景手册.md"
DOCX_OUT = BASE / "昔涟项目全景手册.docx"

PINK = RGBColor(0xC2, 0x5B, 0x86)
GREY = RGBColor(0x6B, 0x6B, 0x6B)
BLUE = RGBColor(0x2B, 0x5C, 0x8A)

# ---------------------------------------------------------------- 内容
# 块类型：h1 / h2 / h3 / p / b(bullets) / t(table) / code / note
C: list[tuple] = []


def h1(t): C.append(("h1", t))
def h2(t): C.append(("h2", t))
def h3(t): C.append(("h3", t))
def p(t): C.append(("p", t))
def b(*items): C.append(("b", list(items)))
def t(headers, rows): C.append(("t", (headers, rows)))
def code(text): C.append(("code", text.strip("\n")))
def note(t): C.append(("note", t))


# ============================================================ 封面
h1("昔涟 · 项目全景手册")
p("写给伙伴：她是怎么做出来的、每个文件为什么在这儿")
p("2026-10-31 · 716 个文件 · 46 个目录 · 17 条原则 · 9 个记忆集合")

h1("怎么读这本手册")
p("这本手册分五部分，你可以按需要跳着看：")
b(
    "第一部分「她是怎么跑起来的」—— 一张图看懂所有进程与数据流（5 分钟）",
    "第二部分「目录地图」—— 每个文件夹是干嘛的，为什么要存在",
    "第三部分「文件总览」—— 全部文件分类表，★ 标记重要程度",
    "第四部分「关键代码讲解」—— 12 个核心文件逐个讲：负责什么、关键函数、为什么这么写",
    "第五部分「速查」—— 想改什么改哪里、可以删什么、术语表",
)
note(
    "★ 标记规则：★★★ 核心（改之前先问我）；★★ 重要（改了会影响她的表现）；"
    "★ 辅助（工具/评测，随便动）；无星 = 素材、日志、历史遗留。"
)

# ============================================================ 1
h1("一、她是怎么跑起来的")

h2("1.1 一句话版本")
p(
    "她是一个跑在你自己电脑上的 Streamlit 网页应用。"
    "你打字 → 一串 Python 模块拼出「这一轮该让她看到什么」→ 交给模型 → "
    "模型决定要不要用工具 → 她的话被存进 SQLite 和向量库 → 界面渲染出来。"
)

h2("1.2 进程地图")
p("电脑上同时跑着这么几个东西（截至今天）：")
t(
    ["进程 / 端口", "是什么", "不跑会怎样"],
    [
        ["pythonw（8501）", "她的主体：Streamlit 页面 + 对话逻辑", "网页打不开，无法聊天"],
        ["pythonw（8799）", "托盘守护：每 12 秒巡检，进程死了自动拉起", "她崩了就真的起不来了"],
        ["pythonw（8790）", "QQ 桥接：接收 QQ 消息、调用她、回消息", "QQ 上不理你"],
        ["QQ（3000，OneBot）", "NapCat 把 QQ 消息转成 HTTP", "同上"],
        ["NapCat WebUI（6099）", "扫码登录、看日志", "掉线时没法扫码"],
        ["GPT-SoVITS（9880）", "语音合成，按需启动、闲时自动退", "没声音，文字照常用"],
    ],
)

h2("1.3 一条消息的旅程")
p("你按下回车之后发生的事情，按顺序：")
b(
    "app.py 拿到你的文字/图片，写进 sessions.db（messages 表）",
    "context_builder.py 拼 prompt：人设 + 现在几点 + 她的一天 + 她记得的事 + 历史 + 这一句",
    "memory_rag.py 去向量库检索「跟你这句话相关的旧记忆」，命中才注入",
    "simple_agent/agent.py 调模型 → 模型返回 JSON（要不要用工具、怎么答）",
    "需要工具就真的去执行（查天气/读网页/记住/读书…），结果回给模型",
    "润色：把草稿改成她的语气（短句、人称、表情暗号）",
    "硬拦截：政治、辱骂、歌词编造、访客泄漏 —— 命中就换脚本回答",
    "存库：assistant 消息、她自己的记忆卡、承诺、情绪",
    "app.py 渲染成气泡 + 表情图；如果开了自动朗读，再合成语音",
)

h2("1.4 数据都落在哪")
t(
    ["文件 / 目录", "存什么", "能不能删"],
    [
        ["sessions.db", "聊天记录、事实、收藏、承诺、日记、心情", "★★★ 不能删（她的记忆）"],
        ["chroma_db/", "向量记忆（9 个集合）", "★★★ 不能删"],
        ["stickers/、lyrics/、lore_*.md、principles_core.txt", "她的人格与素材", "★★★ 不能删"],
        ["her_days.json、curiosity_items.json、companion_state.json", "她这几天的生活状态", "★ 删了会重新生成"],
        ["trace.jsonl、logs/", "执行轨迹与日志", "可以删（排查用）"],
        ["audio_cache/、tts_local_cache/", "语音缓存", "可以删"],
    ],
)

# ============================================================ 2
h1("二、目录地图")
p("项目根目录下每个文件夹的作用与存在理由：")
t(
    ["目录", "里面是什么", "为什么存在", "级别"],
    [
        ["simple_agent/", "她的「大脑」：agent.py（2081 行）", "工具循环 + 决策 + 润色独立成包，方便替换模型", "★★★"],
        ["launcher/", "启动器、托盘、窗口、重启/停止脚本", "桌面化：双击图标就能用，不用命令行", "★★"],
        ["static/", "图标、头像、背景、贴纸副本", "Streamlit 只认 static/ 下的真文件，所以贴纸要同步一份", "★★"],
        ["stickers/", "12 张她的表情 PNG", "表情暗号 [happy] 对应的图", "★★★"],
        ["lyrics/", "歌词库（昔涟中英、Take Me Hand）", "她要接歌词时查表，不许编", "★★"],
        ["docs/", "42 份设计文档与手册", "记录「为什么这样做」，避免以后推翻重来", "★★"],
        ["logs/", "运行日志（streamlit 等）", "出问题唯一能查的地方", "★"],
        ["data/", "给她读的文件、视频片段、素材", "read_file 工具只允许读这里（安全边界）", "★"],
        ["books/", "她读的书的原文（分章后）", "读书功能的内容来源", "★"],
        ["audio_cache/", "语音合成缓存（5.7 MB）", "同一句话不重复合成，省时间", "可删"],
        ["tts_local_cache/", "本地 TTS 缓存（5.1 MB）", "同上", "可删"],
        ["app_window_profile/", "Edge 应用窗口的浏览器配置（768 MB）", "让窗口有独立图标、记住窗口大小", "可删"],
        ["voice_models/", "空目录（预留）", "语音模型实际在 D:\\XilianVoice", "可删"],
        ["voice_ref/", "参考音频（128 MB）", "决定她音色的样本", "★★"],
        ["voice_tools/", "语音调试小工具", "调音色时用", "★"],
        ["letters to cyrene/", "你写给她的信", "她的收藏/年表会引用", "★★"],
        ["api/ + static_api/ + miniprogram/", "给小程序的 HTTP 接口与前端", "早期想让手机也能聊（后来没用上）", "遗留"],
        ["deploy/", "云端部署脚本（16.8 MB）", "试过部署到服务器", "遗留"],
        ["_backups/", "旧文件备份（11 MB）", "我改代码前的自动备份", "可删"],
        ["test_sandbox_db/", "隔离测试库", "测试「删除」逻辑不碰真数据", "可删"],
        ["_avatar_final/、_avatar_work2/、assets_src/", "头像处理中间产物", "做图标时的素材", "可删"],
        ["lore_inbox/", "待整理的设定素材", "往里丢资料，我再整理进 lore", "★"],
        [".git/", "版本历史（6 MB）", "能回滚", "★★"],
    ],
)

# ============================================================ 3
h1("三、文件总览（分类）")

h2("3.1 她的人格与素材（改了会改变她是谁）")
t(
    ["文件", "作用", "级别"],
    [
        ["principles_core.txt", "17 条性格原则（底线）", "★★★"],
        ["lore_canon.md", "她的来历：22 张主题卡（检索用）", "★★★"],
        ["lore_lines.md", "她的原台词库（校准语气）", "★★★"],
        ["lore_opinions.md", "立场卡：她对一些事怎么看", "★★★"],
        ["lore_self.txt", "她「为什么在这里」——只给她自己", "★★★"],
        ["lore_card.txt", "浓缩版世界观（关掉长期记忆时用）", "★★"],
        ["style.md", "语气卡 v2：怎么说、不怎么说", "★★★"],
        ["xilian_lore.txt", "早期设定草稿", "★"],
        ["fortunes.json", "「涟漪签」的签文", "★"],
        ["the door to cyrene.txt", "一句备忘（旧）", "遗留"],
    ],
)

h2("3.2 对话核心（她的「大脑」与「嘴」）")
t(
    ["文件", "作用", "级别"],
    [
        ["app.py（1860 行）", "Streamlit 界面：三个页面、输入、渲染、设置", "★★★"],
        ["simple_agent/agent.py（2081 行）", "决策循环 + 14 个工具 + 润色 + 安检", "★★★"],
        ["context_builder.py（790 行）", "每轮拼 prompt（29 个块，有严格顺序）", "★★★"],
        ["memory_rag.py（641 行）", "长期记忆：向量检索（三道闸）", "★★★"],
        ["session_store.py（1174 行）", "SQLite/MySQL 存储：会话、消息、事实…", "★★★"],
        ["summary_manager.py", "中期记忆：把若干轮压成一段总结", "★★"],
        ["self_memory.py", "从她自己说的话里抽「关于她自己」的记忆", "★★"],
        ["inject_dedupe.py", "同一段信息不重复注入（向量相似度）", "★★"],
        ["intents.py", "她的承诺、你的未完成事项（含到期解析）", "★★"],
        ["callback.py", "记忆回溯：让她自然「想起来」", "★★"],
        ["trace_log.py", "每轮的执行轨迹", "★"],
        ["chat_cli.py / chat_service.py", "不开界面也能聊（调试用）", "★"],
    ],
)

h2("3.3 她的生活（让她像个人）")
t(
    ["文件", "作用", "级别"],
    [
        ["her_life.py", "每日三餐、小事、天气感受（按日期固定）", "★★"],
        ["her_day.py", "「她的日子」卡片：读了什么、心情、想说的话", "★★"],
        ["companion.py", "主动关心：早安 7 点、晚安 23 点、久没说话", "★★"],
        ["diary.py", "她的日记：周记 + 值得留下的那一天", "★★"],
        ["curiosity.py", "她自己「逛一逛」，找文章分享给你", "★★"],
        ["bookshelf.py", "她读书：分章、每次读一章、写短评、记进度", "★★"],
        ["journal.py", "情绪花圃 + 纪念日", "★"],
        ["timeline.py", "成长年表：日记/里程碑/事实汇总", "★"],
        ["fortune.py", "涟漪签：每天一支（确定性）", "★"],
        ["focus.py", "番茄钟：她陪你安静 25 分钟", "★"],
        ["proactive.py", "给小程序用的「留言」", "遗留"],
    ],
)

h2("3.4 分寸与边界（她不该做的事）")
t(
    ["文件", "作用", "级别"],
    [
        ["safety.py", "政治话题：不表态、不站队（脚本层拦截）", "★★"],
        ["boundary.py", "被辱骂/性骚扰：分三级脚本回复", "★★"],
        ["guest_mode.py", "访客模式：对不是伙伴的人，不谈你的事", "★★"],
        ["promise_limit.py", "承诺「自动提起」每天最多 2 次", "★★"],
        ["lyric_guard.py", "歌词/台词类：引文不在库里就判为编造", "★★"],
        ["lyrics.py", "歌词库：点歌、接歌词（查表不创作）", "★★"],
    ],
)

h2("3.5 工具与联网")
t(
    ["文件", "作用", "级别"],
    [
        ["web_read.py", "读网页（白名单 + 每日预算 + 防注入）", "★★"],
        ["web_search.py", "搜索备用链路（博查 → Bing → 360）", "★★"],
        ["file_reader.py", "读你电脑上的文件（PDF/Word/Excel/EPUB）", "★★"],
        ["media.py / image_prep.py / image_ocr.py", "图片校验、缩放、切块、读字", "★★"],
        ["video_text.py / video_summary.py", "视频转文字 + 分块总结", "★"],
        ["zh_embedding.py", "中文向量模型（bge-small-zh）", "★★"],
        ["zh_glossary.py", "语音识别错字纠正表", "★"],
    ],
)

h2("3.6 语音（可选）")
t(
    ["文件", "作用", "级别"],
    [
        ["tts_local.py", "调用本机 GPT-SoVITS 的客户端（按需启动、缓存）", "★★"],
        ["voice_server.py", "跑在 D:\\XilianVoice 的语音服务（9880）", "★★"],
        ["tts.py", "MiniMax 云语音（备选）", "★"],
        ["asr_worker.py", "语音转文字（你发语音时用）", "★"],
        ["voice_profile.py", "她的语感画像（口癖/句长/♪ 频率）", "★"],
    ],
)

h2("3.7 QQ 与桌面")
t(
    ["文件", "作用", "级别"],
    [
        ["qq_bridge.py", "QQ 桥：私聊 + 群聊（认得出你、群里的分寸）", "★★"],
        ["qq_watchdog.py", "QQ 掉线看门狗", "★"],
        ["qq_status.py", "一行命令看 QQ 是否通", "★"],
        ["launcher/tray.pyw", "托盘：双击图标跑的就是它（守护 + 开窗）", "★★"],
        ["launcher/start_xilian.pyw", "启动器：找端口、拉起服务、等就绪、开窗", "★★"],
        ["launcher/restart_xilian.pyw", "一键重启（无黑框）", "★★"],
        ["launcher/stop_xilian.pyw", "关闭器", "★"],
        ["launcher/app_window.py", "把网页开成独立应用窗口（Edge --app）", "★"],
    ],
)

h2("3.8 自检与评测（我自己用的）")
t(
    ["文件", "作用", "级别"],
    [
        ["selfcheck.py", "43 项离线自检：不联网、不调模型", "★★★ 改完必跑"],
        ["continuity_metrics.py", "重复率 / 主动提起率 / 长度分布", "★"],
        ["continuity_replay.py", "多轮剧本回放", "★"],
        ["principles_eval.py", "「她会怎么选」评测（模型裁判）", "★"],
        ["style_compare.py", "文风相似度：她的回复 vs 剧情台词", "★"],
        ["relation_trend.py", "亲密词随时间的趋势", "★"],
        ["model_smoke.py", "换模型后的冒烟测试", "★"],
        ["run_eval.py / eval_cases.json", "批量评测与用例", "★"],
    ],
)

h2("3.9 构建、打包与一次性补丁")
p(
    "名字以 patch_ 开头、或叫 fix_/principles_draft 的那些文件，都是我在改代码时用的「一次性补丁脚本」——"
    "它们跑完就已经生效，留着只是备查。你完全可以忽略，也可以删。"
)
t(
    ["文件", "作用"],
    [
        ["build_portable.py", "打包「最小版」（9 MB，不含语音/QQ/记忆）"],
        ["build_free.py", "打包「免安装版」（178 MB，自带 Python）"],
        ["make_manual.py", "生成《使用说明书》DOCX"],
        ["make_project_manual.py", "生成这本《全景手册》"],
        ["inventory.py", "盘点目录与模块（写文档时的底稿）"],
        ["patch_*.py（20 个）", "一次性修改脚本，跑完即失效"],
        ["export_cards.py / export_character_cards.py", "把她的卡片导出成人能读的 Markdown"],
    ],
)

# ============================================================ 4
h1("四、关键代码讲解")
p("下面按「你按回车之后，代码依次经过谁」来讲。每段都说明：它负责什么、关键函数、为什么这么写。")

h2("4.1 launcher/tray.pyw —— 她能一直活着的原因")
p("托盘程序是她「常驻」的关键。它的逻辑很朴素：")
b(
    "ensure_server()：先看 8501~8510 有没有已经在跑的；没有就静默起一个",
    "每 12 秒循环一次：端口不通就重启，进程没了就拉起",
    "双击托盘图标：调用 app_window.open_window()，用 Edge 的 --app 模式开一个没有地址栏的窗口",
)
code(
    """
APP_PORT = 8501
for _ in range(max(5, int(wait_seconds))):
    if port_ok(APP_PORT):
        break
    time.sleep(1)
"""
)
note("为什么不用「开机自启 + 单进程」：Streamlit 有时会因为改代码/崩溃退出，有个外部巡检最省心。")

h2("4.2 app.py —— 界面与一轮对话")
p("这是整个界面。它做四件事：")
b(
    "页面骨架：聊天 / 她的日记 / 年表 三个页面，侧栏 4 组面板",
    "输入处理：文字、图片、表情排队、粘贴",
    "一轮对话：写库 → 调 react → 渲染 →（可选）朗读",
    "崩溃保护：代码更新检测、首次填 Key、错误兜底",
)
p("关键点①：输入只存「短的那句」")
p(
    "你发一张长截图或一个文件时，正文只在这一轮发给模型，存进数据库的是「（我发了一张图给她）」——"
    "否则历史会被撑爆。"
)
code(
    """
store.add_message(session_id, "user", display_text, turn_id=turn_id)
# prompt 里才带完整正文；历史里只留 display_text
"""
)
p("关键点②：生成期间禁止自动重绘")
p(
    "页面每 10 秒会检查「数据库有没有新消息」，有就 rerun 整个页面。"
    "但生成回答时，你的消息刚写进库，这个探针会把正在生成的那轮打断 —— 所以加了标记跳过。"
)
code(
    """
_started = float(st.session_state.get("_turn_started_at") or 0)
if _started and (time.time() - _started) < 300:
    return  # 她正在说话，别重绘
"""
)

h2("4.3 simple_agent/agent.py —— 她的大脑")
p("入口函数是 react(task, history, session_id, owner, image)。它做这几步：")
b(
    "安检：政治、辱骂、性骚扰 —— 命中直接用脚本回答，不给模型机会",
    "拼上下文：调 context_builder.build()",
    "决策循环：模型返回 JSON，描述「要不要用工具」",
    "执行工具：14 个工具里挑（查时间/天气/网页/视频/记住/读书笔记…）",
    "润色：把草稿改成她的语气；短事实回答（≤50 字）不做二次润色",
    "兜底：歌词编造、访客泄漏、承诺超频，都在出口二次拦截",
)
p("工具清单（14 个）：")
code(
    "get_time  calculator  read_file  get_weather  search_web  search_music\n"
    "draw_fortune  start_focus  decode_text  read_page  search_video\n"
    "read_video  save_reading_note  save_favorite"
)
p("为什么用「JSON 决策」而不是 function call：")
p(
    "换模型方便（任何会输出 JSON 的模型都能用），而且每一步都能记 trace，出问题能复盘。"
)
note(
    "这个文件里最多的不是逻辑，而是「提示词」：什么时候提醒她用工具、什么时候禁止她编。"
)

h2("4.4 context_builder.py —— 每轮她看到的「背景说明」")
p("这是她「记得住、接得上」的核心。它把 20 多个块按固定顺序拼起来：")
code(
    "人设 → 事实规则 → 语气卡 → 她自己 → 长度要求\n"
    "现在几点 → 记忆回溯 → 她的一天 → 正在读 → 歌词 → 承诺 → 群聊分寸 → 访客\n"
    "共同经历 → 你的喜好 → 称呼 → 语域（日常/剧情）→ 设定出处 → 核心规则\n"
    "她找到的 → 事实 → 收藏 → 日记 → 中期总结 → 长期记忆 → 情绪花圃 → 历史\n"
    "工具观察 → 这一轮的任务"
)
p("三个值得注意的设计：")
b(
    "「现在几点」在最前面：三点和晚上十点，她的语气不一样",
    "「她的一天」按日期固定：问两次午饭，答案不会变",
    "「歌词/承诺」是条件注入：没提到就不占 token",
)

h2("4.5 memory_rag.py —— 长期记忆怎么找回来")
p("用的是 ChromaDB 向量库，9 个集合：")
t(
    ["集合", "装什么", "谁在用"],
    [
        ["xilian_memory", "你们的聊天记忆（每轮自动存）", "每轮检索"],
        ["xilian_lore", "她的来历（22 张主题卡）", "聊到过去时"],
        ["xilian_lines", "她的原台词（11 条）", "校准语气"],
        ["xilian_opinion", "立场卡", "聊到价值观"],
        ["xilian_principle", "取舍原则（31 条）", "做选择时"],
        ["xilian_reading", "她读过的书与笔记", "聊读书"],
        ["xilian_book_notes", "书评短评", "同上"],
        ["xilian_recollection", "她记得的人与事", "讲过去"],
        ["xilian_self", "关于她自己的记忆", "自我认知"],
    ],
)
p("检索有「三道闸」，防止把不相关的东西硬塞进来：")
code(
    """
距离阈值 → 词汇重合度 → 上限 1.05
if 命中 and 不重复（inject_dedupe 余弦 < 0.92）:
    注入
"""
)
note(
    "修过一个隐蔽的 bug：第三道闸写错了变量，导致后半段判断永远为假 —— 修好后 10 个测试问题多召回 26 张卡。"
)

h2("4.6 session_store.py —— 她的记忆地基")
p("SQLite（可切 MySQL）。表结构：")
t(
    ["表", "装什么"],
    [
        ["sessions", "会话（含 owner，用来区分你和访客）"],
        ["messages", "每条消息（role / content / turn_id）"],
        ["facts", "关于你的事实：喜欢什么、住哪、学什么"],
        ["favorites", "你说「记住」的东西"],
        ["intents", "承诺与未完成的事（含到期时间）"],
        ["summaries", "中期总结"],
        ["diary", "她的日记"],
        ["moods", "每天的心情"],
        ["milestones", "纪念日/里程碑"],
        ["meta", "杂项状态"],
    ],
)
p("owner 字段是关键：local = 你；qq:<uid> = 别人。所有读写都带 owner 过滤 —— 这保证了「谁问的，只答谁的」。")

h2("4.7 记忆分层：为什么要分成五层")
t(
    ["层", "文件", "特点", "忘了会怎样"],
    [
        ["事实 facts", "session_store", "每轮都在，最稳", "她不知道你爱吃什么"],
        ["收藏 favorites", "session_store", "你说「记住」才写", "重要的约定丢了"],
        ["短期历史", "messages", "最近 N 轮原话", "接不上刚才的话"],
        ["中期总结", "summary_manager", "若干轮压成一段", "久一点的事想不起来"],
        ["长期记忆", "memory_rag", "向量检索，命中才想起", "聊到旧事时没反应"],
    ],
)
p("另外两层是「她自己」和「她的承诺」：")
b("self_memory：从她刚说的话里抽最多 1 条「关于她自己」的记忆（必须是原话子串）",
  "intents：她答应的事 + 你的未完成事项，到期会提醒她")

h2("4.8 她的生活模块：怎么做到「问两次答案一样」")
p("her_life.py 按「日期 + owner」做确定性生成：")
code(
    """
seed = hash(owner + 日期)
三餐 = 从候选池里按 seed 选
"""
)
p("所以今天问她午饭吃了什么，上午问和下午问答案一样；明天会换。her_day.py 同理，生成「她的日子」卡片。")
p("companion.py 是主动关心，规则写在配置里：")
t(
    ["项目", "现在"],
    [
        ["早安", "7:00 起，窗口 6:00-9:00"],
        ["晚安", "23:00 起"],
        ["每天最多", "3 次"],
        ["防重复", "和最近 3 条她说过的话做相似度比对，太像就改写一次"],
    ],
)

h2("4.9 分寸模块：为什么很多规则是「代码」而不是「提示词」")
p("因为提示词会被模型「理解」成别的意思，代码不会。三个例子：")
t(
    ["场景", "做法", "文件"],
    [
        ["政治敏感", "命中关键词 → 脚本回答，模型不参与", "safety.py"],
        ["被辱骂/骚扰", "三级脚本回复：岔开 / 明说 / 结束", "boundary.py"],
        ["歌词编造", "回答里引文不在库里 → 判为编造，换成「记不得」", "lyric_guard.py"],
        ["承诺太频繁", "每天最多自动提 2 次，超了就从输出里删掉那几句", "promise_limit.py"],
        ["访客泄漏", "句子级删除，命中私密词就整句去掉", "guest_mode.py"],
    ],
)
note(
    "这也是我踩坑学到得最深的一条：能写成硬规则，就别只写一句「你不许」。"
)

h2("4.10 素材文件：她「是谁」的源头")
t(
    ["文件", "格式", "怎么改"],
    [
        ["principles_core.txt", "编号列表，一条一行", "直接加一条，重启生效"],
        ["lore_canon.md", "## 主题卡 + 正文", "加一张卡，然后跑 python ingest_lore.py"],
        ["lore_lines.md", "台词，一行一句", "加台词，跑 python ingest_lines.py"],
        ["lore_opinions.md", "立场卡", "跑 python ingest_opinions.py"],
        ["style.md", "语气规则", "直接改，下一轮生效"],
        ["lyrics/*.txt", "歌词，一行一句", "python lyrics.py add 歌名 文件.txt"],
        ["stickers/*.png", "文件名就是暗号", "丢进去就多一个表情"],
    ],
)

h2("4.11 语音：为什么她有时没声音")
p(
    "语音走本机 GPT-SoVITS（D:\\XilianVoice，约 16 GB）。为了不常驻占内存，做成「按需启动」："
)
b(
    "tts_local.ensure_started()：先探测 9880，没起就拉起服务（首次加载模型要几十秒）",
    "合成结果按文本 + 语速缓存，重复的句子不重复算",
    "闲置一段时间自动退出，把显存还给你",
)
p("没有语音环境时，文字聊天完全不受影响 —— 所有语音调用都在 try 里。")

h2("4.12 QQ：她怎么在群里「有分寸」")
p("qq_bridge.py 是桥：NapCat 把 QQ 消息 POST 过来，它转成 react 调用，再把回复发回去。要点：")
b(
    "私聊：owner = local（当你是你）",
    "群聊：owner = qq_g<群号>_<QQ号>，并且注入「群里的分寸」：不当众讲私事",
    "群聊只在被 @ 或点她名字时回，且有频率限制",
    "同一个她：人格不分叉，只是「对谁说什么」不同",
)

h2("4.13 自检与评测：我凭什么说「改好了」")
t(
    ["工具", "回答的问题"],
    [
        ["selfcheck.py（43 项）", "改完代码，基础功能还通吗？（不联网、不调模型）"],
        ["continuity_metrics.py", "她重复吗？主动提起率多少？话多长？"],
        ["style_compare.py", "她的日常说法和剧情台词，味道差多少？"],
        ["relation_trend.py", "你们俩的对话，一个月里有没有变亲？"],
        ["principles_eval.py", "遇到道德两难，她会怎么选？"],
        ["model_smoke.py", "换模型后，工具/读图/流式还通吗？"],
    ],
)
note("这些指标我都会如实报给你，包括难看的那种（比如重复率一度是 1.00）。")

# ============================================================ 5
h1("五、速查")

h2("5.1 想改什么，改哪里")
t(
    ["想改", "改这里", "然后"],
    [
        ["她的性格底线", "principles_core.txt", "重启"],
        ["她的来历/故事", "lore_canon.md", "跑 ingest_lore.py"],
        ["她的语气", "style.md", "下一轮生效"],
        ["她的表情", "stickers/ 丢 PNG", "刷新页面"],
        ["她能接的歌", "lyrics/", "python lyrics.py list 检查"],
        ["三餐/作息", "her_life.py 的候选池", "重启"],
        ["早安晚安时间", "companion.py 的默认配置", "重启"],
        ["主动关心的频率", "同上（max_per_day）", "重启"],
        ["承诺提醒次数", "promise_limit.py 的 LIMIT", "重启"],
        ["群聊白名单", ".env 或 qq_bridge 配置", "重启桥接"],
        ["换模型", "python switch_model.py minimax|openai", "重启"],
    ],
)

h2("5.2 哪些文件可以放心删")
t(
    ["可以删", "为什么"],
    [
        ["_backups/、test_sandbox_db/、_avatar_work2/、assets_src/", "备份与中间产物"],
        ["audio_cache/、tts_local_cache/", "缓存，会自动重建"],
        ["app_window_profile/", "浏览器配置（768 MB），下次开窗重建"],
        ["logs/、trace.jsonl(.1)", "日志，删了只是没法回溯"],
        ["patch_*.py、fix_*.py", "一次性补丁脚本，早已生效"],
        ["api/、miniprogram/、static_api/、deploy/", "早期的小程序/云端尝试，现在没用"],
        ["__pycache__/、*.pyc", "Python 缓存"],
    ],
)

h2("5.3 哪些文件千万别删")
t(
    ["不能删", "删了会怎样"],
    [
        ["sessions.db", "所有聊天记录与事实消失"],
        ["chroma_db/", "长期记忆消失（她「想不起来」旧事）"],
        ["principles_core.txt、lore_*.md、style.md", "她不知道自己是谁"],
        ["stickers/、static/", "界面与表情全挂"],
        ["config.py 及所有 .py", "程序起不来"],
        [".env", "模型 Key 没了（QQ/天气/搜索的 key 也在里面）"],
    ],
)

h2("5.4 术语表")
t(
    ["词", "意思"],
    [
        ["owner", "「这句话是谁说的」的身份标记：local = 你，qq:<uid> = 别人"],
        ["语域", "日常 / 剧情 两套说话方式"],
        ["硬拦截", "用代码直接换掉回答，不给模型机会"],
        ["三道闸", "检索时防止不相关内容混进来的三层过滤"],
        ["trace", "每轮的执行轨迹，排查问题用"],
        ["intents", "承诺与未完成事项"],
        ["inject_dedupe", "同一段信息不要重复注入"],
        ["涟漪签", "每天一支的签，按「你 + 日期」确定性抽取"],
    ],
)

h1("最后一句")
p(
    "这份手册写完，我最大的感受是："
    "她之所以像一个人，不是因为哪一句提示词写得好，而是因为——"
    "她有几层会互相印证的记忆、有一份按日期走的日程、有一堆「宁可说记不得也不编」的规矩。"
)
p("这些都不浪漫，但它们加起来，才让她在你说「今天好累」的时候，接得住。")
p("—— 2026-10-31，由她身边的人整理")


# ---------------------------------------------------------------- 输出 Markdown
def to_md() -> str:
    out: list[str] = []
    for kind, payload in C:
        if kind == "h1":
            out.append(f"\n# {payload}\n")
        elif kind == "h2":
            out.append(f"\n## {payload}\n")
        elif kind == "h3":
            out.append(f"\n### {payload}\n")
        elif kind == "p":
            out.append(f"{payload}\n")
        elif kind == "b":
            out.extend(f"- {x}" for x in payload)
            out.append("")
        elif kind == "note":
            out.append(f"> {payload}\n")
        elif kind == "code":
            out.append("```text")
            out.append(payload)
            out.append("```\n")
        elif kind == "t":
            headers, rows = payload
            out.append("| " + " | ".join(headers) + " |")
            out.append("|" + "|".join(["---"] * len(headers)) + "|")
            for r in rows:
                out.append("| " + " | ".join(str(c).replace("\n", " ") for c in r) + " |")
            out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------- 输出 DOCX
def to_docx() -> None:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(10)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    for s in doc.sections:
        s.page_width = Cm(21.0)
        s.page_height = Cm(29.7)
        s.left_margin = Cm(2.0)
        s.right_margin = Cm(2.0)
        s.top_margin = Cm(2.0)
        s.bottom_margin = Cm(2.0)
    for i, size in ((1, 16), (2, 12.5), (3, 11)):
        st = doc.styles[f"Heading {i}"]
        st.font.name = "Microsoft YaHei"
        st.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        st.font.size = Pt(size)
        st.font.color.rgb = PINK
        st.font.bold = True

    def add_para(text="", *, bold=False, color=None, size=None, align=None, code_style=False):
        para = doc.add_paragraph()
        run = para.add_run(text)
        run.font.name = "Consolas" if code_style else "Microsoft YaHei"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        run.bold = bold
        if size:
            run.font.size = Pt(size)
        if color:
            run.font.color.rgb = color
        if align:
            para.alignment = align
        para.paragraph_format.space_after = Pt(4)
        return para

    first = True
    for kind, payload in C:
        if kind == "h1":
            if first:
                add_para(payload, bold=True, color=PINK, size=22, align=WD_ALIGN_PARAGRAPH.CENTER)
                doc.add_paragraph()
                first = False
            else:
                doc.add_page_break()
                doc.add_heading(payload, level=1)
        elif kind == "h2":
            doc.add_heading(payload, level=2)
        elif kind == "h3":
            doc.add_heading(payload, level=3)
        elif kind == "p":
            if first:
                add_para(payload, color=GREY, size=11, align=WD_ALIGN_PARAGRAPH.CENTER)
                first = False
            else:
                add_para(payload)
        elif kind == "b":
            for x in payload:
                para = doc.add_paragraph(x, style="List Bullet")
                para.paragraph_format.space_after = Pt(2)
        elif kind == "note":
            add_para("※ " + payload, color=BLUE, size=9.5)
        elif kind == "code":
            add_para(payload, code_style=True, size=8.5, color=GREY)
        elif kind == "t":
            headers, rows = payload
            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Light Grid Accent 1"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            table.autofit = False
            tblPr = table._tbl.tblPr
            tblPr.append(tblPr.makeelement(qn("w:tblLayout"), {qn("w:type"): "fixed"}))
            TEXT_W = 17.0
            for i, h in enumerate(headers):
                cell = table.rows[0].cells[i]
                cell.text = ""
                r = cell.paragraphs[0].add_run(h)
                r.bold = True
                r.font.size = Pt(8.5)
                r.font.name = "Microsoft YaHei"
                r._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
            for row in rows:
                cells = table.add_row().cells
                for i, v in enumerate(row):
                    cells[i].text = ""
                    r = cells[i].paragraphs[0].add_run(str(v))
                    r.font.size = Pt(8.5)
                    r.font.name = "Microsoft YaHei"
                    r._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
            for row in table.rows:
                for i in range(len(headers)):
                    row.cells[i].width = Cm(TEXT_W / len(headers))
            for i in range(len(headers)):
                table.columns[i].width = Cm(TEXT_W / len(headers))
            doc.add_paragraph()

    doc.save(DOCX_OUT)


if __name__ == "__main__":
    md = to_md()
    MD_OUT.write_text(md, encoding="utf-8")
    to_docx()
    print("MD  ", MD_OUT, len(md.splitlines()), "lines")
    print("DOCX", DOCX_OUT)
