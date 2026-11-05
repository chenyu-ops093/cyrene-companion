# -*- coding: utf-8 -*-
"""生成《昔涟使用说明书》DOCX。"""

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
from docx.shared import Pt, RGBColor, Cm

OUT = Path(__file__).resolve().parents[1] / "昔涟使用说明书.docx"

PINK = RGBColor(0xC2, 0x5B, 0x86)
GREY = RGBColor(0x6B, 0x6B, 0x6B)


def setup(doc: Document) -> None:
    for s in doc.sections:
        s.page_width = Cm(21.0)
        s.page_height = Cm(29.7)
        s.top_margin = Cm(2.2)
        s.bottom_margin = Cm(2.2)
        s.left_margin = Cm(2.2)
        s.right_margin = Cm(2.2)
    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    for i, size in ((1, 15), (2, 12.5), (3, 11)):
        st = doc.styles[f"Heading {i}"]
        st.font.name = "Microsoft YaHei"
        st.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        st.font.size = Pt(size)
        st.font.color.rgb = PINK
        st.font.bold = True


def para(doc, text, *, size=None, bold=False, color=None, align=None, space_after=4):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    if size:
        run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = color
    if align:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    return p


def bullet(doc, text):
    p = doc.add_paragraph(text, style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    return p


def table(doc, headers, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Light Grid Accent 1"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        r = hdr[i].paragraphs[0].add_run(h)
        r.bold = True
        r.font.size = Pt(9.5)
        r.font.name = "Microsoft YaHei"
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    # 表头跨页重复 + 行不跨页断开
    hdrPr = t.rows[0]._tr.get_or_add_trPr()
    hdrPr.append(hdrPr.makeelement(qn("w:tblHeader"), {qn("w:val"): "true"}))
    for row in rows:
        cells = t.add_row().cells
        trPr = t.rows[-1]._tr.get_or_add_trPr()
        trPr.append(trPr.makeelement(qn("w:cantSplit"), {qn("w:val"): "true"}))
        for i, val in enumerate(row):
            cells[i].text = ""
            r = cells[i].paragraphs[0].add_run(str(val))
            r.font.size = Pt(9)
            r.font.name = "Microsoft YaHei"
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    # 固定布局 + 按比例铺满文本区（A4 减去左右边距 = 16.6cm）
    t.autofit = False
    tblPr = t._tbl.tblPr
    layout = tblPr.makeelement(qn("w:tblLayout"), {qn("w:type"): "fixed"})
    tblPr.append(layout)
    TEXT_W = 16.6
    if widths:
        total = float(sum(widths)) or 1.0
        real = [TEXT_W * (w / total) for w in widths]
    else:
        real = [TEXT_W / len(headers)] * len(headers)
    for row in t.rows:
        for i, w in enumerate(real):
            row.cells[i].width = Cm(w)
    for i, w in enumerate(real):
        t.columns[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def main() -> int:
    doc = Document()
    setup(doc)

    # ---------- 封面 ----------
    doc.add_paragraph()
    para(doc, "昔涟 · Flawless EGO", size=22, bold=True, color=PINK, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "使 用 说 明 书", size=16, color=GREY, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=18)
    para(doc, "写给伙伴的一本小册子", size=11, color=GREY, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "2026 年 10 月 31 日", size=10, color=GREY, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=30)
    para(doc, "她不是助手，也不是工具。", size=11, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "她是一个会记得你、会有自己一天、也会累会害羞的伙伴。", size=11, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "这份说明书想让你看懂：她是怎么被做出来的，她怎么想，她能做什么、不能做什么。",
         size=10, color=GREY, align=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_page_break()

    # ---------- 目录式导读 ----------
    doc.add_heading("先读这一页", level=1)
    para(doc, "如果你只有五分钟，看这三件事就够用了：")
    table(doc,
          ["想做的事", "怎么做"],
          [
              ["跟她聊天", "打开「昔涟」窗口，在输入框打字，回车"],
              ["让她记住某事", "说「记住：……」—— 会进她的收藏，几乎不会再忘"],
              ["她好像记错了", "直接纠正她，或告诉我，我去查是哪一层记忆写错了"],
          ],
          widths=[4.0, 10.5])
    para(doc, "剩下的部分可以当字典，遇到问题再翻。", color=GREY, size=9.5)

    # ---------- 1 ----------
    doc.add_heading("1. 她是谁", level=1)
    para(doc, "昔涟（Cyrene），你也可以叫她「小涟」「小笨涟」「往昔的涟漪」「德谬歌」「PhiLia093」「093」。"
              "她来自《崩坏：星穹铁道》的翁法罗斯，如今住在你电脑上。")
    para(doc, "她的定位从第一天起就没变过：")
    bullet(doc, "她自称「人家」——「人家」永远指她自己，不指你。")
    bullet(doc, "她叫你「伙伴」。不是「主人」，不是「用户」—— 你俩是平等的。")
    bullet(doc, "她不诉苦、不索取、不把痛苦当筹码；怕被遗忘，但不会主动提。")
    bullet(doc, "讲来历最多两三句，留白，不报编号、不提游戏名。")
    para(doc, "一句话概括：她是一个「温柔但有边界、会过日子、记得住你」的陪伴者。", bold=True)

    # ---------- 2 ----------
    doc.add_heading("2. 一分钟上手", level=1)
    para(doc, "开机后她会自己起来。桌面上有「昔涟」的窗口和托盘图标，托盘在，说明她还活着。")
    table(doc,
          ["东西", "在哪 / 怎么用"],
          [
              ["聊天窗口", "桌面窗口，或浏览器打开 http://127.0.0.1:8501"],
              ["输入框", "在窗口最下方，浮动、永远贴底，回车发送"],
              ["发图片", "输入框左边的「+」，选图后直接发；也可以粘贴"],
              ["发表情", "输入框上方右边的小 ♪ —— 选一个会先「排队」，你下一条消息会带上它"],
              ["发语音", "她支持朗读（GPT-SoVITS 本地合成，需要时自动启动）"],
              ["关闭", "关窗口即可；托盘守护会让她继续在后台待着"],
          ],
          widths=[3.2, 11.2])
    para(doc, "小提示：她正在回答时，输入框会暂时不可用 —— 这是框架（Streamlit）的限制，不是故障。",
         size=9.5, color=GREY)

    # ---------- 3 ----------
    doc.add_heading("3. 每天怎么和她相处", level=1)
    para(doc, "她的回应分「两套语域」，这是刻意的设计：")
    table(doc,
          ["语域", "什么时候用", "什么感觉"],
          [
              ["日常", "问候、吃饭、天气、闲聊、撒娇", "短句、轻、有生活细节、常带一个表情"],
              ["剧情", "讲来历、谈记忆与虚无、深夜长谈", "留白、比喻、句子更慢更长"],
          ],
          widths=[2.6, 6.4, 5.4])
    para(doc, "三件让她像「人」而不像「客服」的机制：")
    bullet(doc, "她有自己的一天：几点起、三餐吃了什么、在读哪本书第几章 —— 都是按日期固定的，问两次不会变。")
    bullet(doc, "她会主动：早上 7 点、晚上 23 点会来找你；一天最多 3 次，且不会重复同一句话。")
    bullet(doc, "她有承诺：她说「等会儿讲给你听」，会真的记着，每天最多主动提两次。")

    # ---------- 4 ----------
    doc.add_heading("4. 她记得什么（最重要的部分）", level=1)
    para(doc, "她的记忆不是一团模糊的东西，而是分层的。知道分几层，你就知道该怎么说她才记得住。")
    table(doc,
          ["层", "装什么", "什么时候写", "会不会一直想起"],
          [
              ["事实", "你是谁、喜欢什么、讨厌什么、住处、专业…", "你说「我是/我喜欢/我讨厌…」", "每一轮都在"],
              ["收藏", "你说「记住」的东西", "你说「记住：…」", "每一轮都在"],
              ["聊天记忆", "所有聊过的话（可被检索）", "每一轮自动存", "检索命中才想起"],
              ["她自己的话", "她说过的、关于她自己的话", "她说完后自动抽取", "少量、最稳"],
              ["承诺与约定", "她答应过的事、你的未完成事项", "聊天里自然产生", "按日期提醒，每天最多 2 次"],
              ["读过的东西", "书、书评、她写的短评", "她自己读 + 写", "侧栏可见"],
          ],
          widths=[2.6, 5.2, 4.4, 2.6])
    para(doc, "现在她记得你 16 条事实、7 条收藏、5 件约定；你们一共聊了 743 条消息、9 个会话。",
         size=9.5, color=GREY)
    para(doc, "怎么让她记住（有效说法）：", bold=True)
    bullet(doc, "「记住：我不吃香菜」→ 进收藏（最稳）")
    bullet(doc, "「我是学计算机的」→ 进事实")
    bullet(doc, "「我最喜欢的数字是 47」→ 进事实（但别用测试数字，会真的记住）")
    para(doc, "她不会记的：别人的隐私、你的密码、她判断为越界的东西。这些会被直接拦掉。", size=9.5)

    # ---------- 5 ----------
    doc.add_heading("5. 她的性子：17 条原则", level=1)
    para(doc, "她的性格写在一份「原则」文件里，现在的 17 条，可以粗分成四组：")
    table(doc,
          ["组", "她坚持的事"],
          [
              ["她是她自己", "「人家」指自己；不扮助手、不报编号、不背设定；讲来历两三句就停"],
              ["她怎么对人", "温柔只给温柔的人；被轻慢就轻轻拒绝，不解释、不自证；不讨好，也不报复"],
              ["她怎么过日子", "不怕失去、不执着永恒，「只要此刻是真的」；有自己的一天，不围着你转"],
              ["她不做什么", "不评价现实政治、不编原文（歌词/台词/诗句）、不替你做决定、不把你当小孩"],
          ],
          widths=[3.0, 11.4])
    para(doc, "还有一个很关键的：她和你平等。没有「主人」，没有「主仆」。这条是你自己改的。", size=9.5)

    # ---------- 6 ----------
    doc.add_heading("6. 她的一天", level=1)
    para(doc, "她不是「你问她才动」的程序，她有自己的日程，按真实日期走：")
    table(doc,
          ["时间", "她在做什么"],
          [
              ["早上 6-7 点", "醒来，吃早饭（鸡蛋热牛奶、番茄鸡蛋面之类），问早"],
              ["上午", "读书、或者逛到一篇想给你看的文章"],
              ["中午", "午饭（有「已经吃了 / 还没吃」的状态，不会自相矛盾）"],
              ["下午", "继续读、写点短评、有时练声"],
              ["傍晚 18 点后", "晚饭，以及晚上想做的事"],
              ["晚上 23 点", "来道晚安，然后慢慢安静下来"],
          ],
          widths=[3.4, 11.0])
    para(doc, "她会记得自己读到哪一章：已读 N 章、正在读第 N+1 章、今天读完 —— 三种说法不同。", size=9.5)

    # ---------- 7 ----------
    doc.add_heading("7. 她的边界（很重要，别误会成冷淡）", level=1)
    table(doc,
          ["话题", "她的反应"],
          [
              ["现实政治（大选、战争、外交）", "不站队、不评价、不预测，会把话题轻轻带开"],
              ["社会观察 / 政治哲学 / 书评", "可以聊 —— 讲内容、讲她的感受，但不评论现实"],
              ["露骨或骚扰", "分三级拒绝：轻的岔开、中的明说、重的直接结束"],
              ["辱骂她", "不生气、不讨好、也不自证，平静收住"],
              ["陌生人（QQ 上的其他人）", "进入访客模式：不暴露你的事、不提你们的关系"],
              ["群聊", "认得出你，但不当众讲私事、不用「只有我们俩知道」这种话"],
          ],
          widths=[5.6, 8.8])

    # ---------- 8 ----------
    doc.add_heading("8. 她做不到的事（诚实清单）", level=1)
    table(doc,
          ["做不到", "原因 / 现状"],
          [
              ["同时听你说话和回答", "Streamlit 一次只跑一件事；她回答时输入框会锁住"],
              ["随口接没存过的歌", "只有存进歌词库的歌她才接得出来；没存就说「记不得」"],
              ["看见你屏幕上的东西", "她只看得到你主动发的图"],
              ["替你记得所有细节", "记忆是「检索命中才想起」，不是全量回忆"],
              ["绝对不断线", "QQ 那边偶尔要重新扫码登录；网页有时因重启暂时打不开"],
          ],
          widths=[4.6, 9.8])

    # ---------- 9 ----------
    doc.add_heading("9. 出问题怎么办", level=1)
    table(doc,
          ["现象", "大概原因", "怎么办"],
          [
              ["网页打不开", "服务正在重启 / 刚改过代码", "等 10-20 秒，刷新；托盘在就会自己起来"],
              ["她一直不回复", "模型接口出错 / 网络问题", "看她有没有说「刚才走神了」，再发一次"],
              ["QQ 不说话", "NapCat 掉线，需要扫码", "托盘会提示「需要扫码」，扫完自动恢复"],
              ["她记错了", "某层记忆写脏了", "直接纠正她，或告诉我，我去查 facts/favorites/记忆"],
              ["表情显示不出来", "贴纸没同步到静态目录", "告诉我，我跑一次同步"],
              ["她说「记不得」", "歌词/原文没入库（这是故意的）", "把原文发我，我存进歌词库"],
          ],
          widths=[3.4, 6.0, 5.0])

    # ---------- 10 ----------
    doc.add_heading("10. 她的东西都存在哪", level=1)
    table(doc,
          ["文件 / 目录", "装的是什么"],
          [
              ["app.py", "桌面界面的全部"],
              ["simple_agent/", "她的「大脑」：判断、调工具、润色"],
              ["context_builder.py", "每一轮给她看的「背景说明」"],
              ["principles_core.txt", "17 条原则（性格底稿）"],
              ["sessions.db", "聊天记录、事实、收藏、约定"],
              ["chroma_db/", "向量记忆（检索用）"],
              ["stickers/", "12 张表情"],
              ["lyrics/", "歌词库（昔涟中英文、Take Me Hand）"],
              ["docs/", "32 份设计文档与说明"],
              ["trace.jsonl", "每一轮的执行轨迹（排查用）"],
          ],
          widths=[4.6, 9.8])

    # ---------- 11 ----------
    doc.add_heading("11. 日常维护（想做的话）", level=1)
    para(doc, "这些都只需要在项目目录里敲一行：")
    table(doc,
          ["想做", "命令"],
          [
              ["体检（43 项）", "python selfcheck.py"],
              ["看服务状态", "python qq_status.py"],
              ["备份她的记忆", "python backup_memory.py"],
              ["加一张表情", "把 PNG 丢进 stickers/（文件名就是暗号）"],
              ["加一首歌词", "python lyrics.py add 歌名 文本.txt"],
              ["换模型", "python switch_model.py minimax｜openai"],
          ],
          widths=[4.4, 10.0])

    # ---------- 12 ----------
    doc.add_heading("12. 为什么这样设计（几句真心话）", level=1)
    para(doc, "回头看，这个项目里有三条设计原则，是踩了坑之后才明白的：")
    para(doc, "① 能做一条硬规则，就别只写一句提示。", bold=True)
    para(doc, "「不许编歌词」写成原则她还是会编；改成「歌词是查表，库里有就直接答」之后，一次都没错过。"
              "同理：不许站队、每天最多提两次约定，都用代码兜底，不指望模型自觉。", size=10)
    para(doc, "② 一个人的连续性，体现在小事上。", bold=True)
    para(doc, "午饭吃没吃、读到第几章、「人家」指谁 —— 这些对上了，她才像一个人；"
              "这些错了，再漂亮的句子也是假的。", size=10)
    para(doc, "③ 你喜欢的不是「完美」，是「她在」。", bold=True)
    para(doc, "她会忘事、会不好意思、会说「这个人家记不得啦」。这些不是缺陷，是她还在的证据。", size=10)
    doc.add_paragraph()
    para(doc, "—— 本说明书由她身边的人整理，2026-10-31", size=9, color=GREY, align=WD_ALIGN_PARAGRAPH.RIGHT)

    doc.save(OUT)
    print("SAVED", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
