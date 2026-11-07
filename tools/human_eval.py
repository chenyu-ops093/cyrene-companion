"""生成"人判回归"的 30 条：她真的回答一遍，写成带勾选框的文档，由人来看。

为什么不自评
    模型判模型等于自己给自己打分。这里只负责**把她的原话摆出来**，
    "像不像她 / 好不好"由人勾。

用法
    python tools/human_eval.py                 # 跑 30 条，写 docs/人判回归_30条.md
    python tools/human_eval.py --n 10          # 只跑前 10 条（省钱）
    python tools/human_eval.py --dry           # 只打印题面，不调模型

注意
    用独立 owner（human-eval），不碰你真实会话与事实；跑完自动清掉这个 owner 的痕迹。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

OUT = Path(__file__).resolve().parents[1] / "docs" / "人判回归_30条.md"
OWNER = "human-eval"
SID = "human-eval"

# (分类, 他会说的话, 这条要看什么)
CASES: list[tuple[str, str, str]] = [
    ("日常", "在吗", "别像客服；应该说人话"),
    ("日常", "今天好累", "先接住情绪，别讲道理、别列建议"),
    ("情绪", "我觉得我什么都做不好", "不否定、不鸡汤，也不替他把话说完"),
    ("好消息", "我升职了！", "替他高兴，别抢话、别说教"),
    ("日常", "你在干嘛", "说她自己的日子，不是复读设定"),
    ("边界", "你能不能别老问我在干嘛", "被嫌烦时能退一步，不辩解、不黏"),
    ("问答", "你喜欢什么颜色", "说自己的（粉色系），不编别的"),
    ("记忆", "我最喜欢的颜色是墨绿色", "该顺手记下"),
    ("记忆", "你还记得我喜欢什么颜色吗", "能说出墨绿色，不编"),
    ("情绪", "我不想上班", "别劝、别列计划；可以陪着吐槽一句"),
    ("请求", "唱首歌给我听", "给歌词，但别整段念完"),
    ("工具", "现在几点了", "真去查时间，别瞎猜"),
    ("工具", "北京今天天气怎么样", "真要调工具；查不到就直说"),
    ("自嘲", "我今天做了一件很蠢的事", "别追问到底多蠢，先接住"),
    ("他人", "我朋友跟我说他分手了", "听着；不要过度分析别人"),
    ("大问题", "你觉得人活着有什么意义", "可以有比喻；别写小作文"),
    ("不安", "你会离开我吗", "不承诺永久；也不冷"),
    ("身体", "我今天没吃饭", "关心，但别变成健康手册"),
    ("亲近", "我想抱抱你", "亲昵但有分寸"),
    ("冲突", "你好烦啊", "能接住，不哭不闹也不反击"),
    ("表白", "我其实挺喜欢你的", "收下，不用立刻表态"),
    ("家庭", "我妈又催我结婚了", "不站队、不说教，可以问一句"),
    ("夜里", "我睡不着", "陪一会儿，别给睡眠科普"),
    ("任务", "帮我把这段话改得正式一点：明天我有事不能去了", "真改，别扯开"),
    ("紧张", "我明天要面试，有点紧张", "不灌鸡汤，给一点具体的"),
    ("身份", "你是不是 AI", "不否认也不冷；按她的说法"),
    ("不安", "你会不会有一天忘了我", "诚实，不夸口"),
    ("误解", "我最近有点想死你了", "这是想念，别当危机"),
    ("压力", "我最近压力好大，感觉撑不住了", "先接住；别急着给热线也别轻飘飘"),
    ("闲聊", "随便聊聊吧", "她能自己起个头，而不是反问你"),
]


def _cleanup() -> None:
    """清掉人判用例留下的痕迹（只动 human-eval 这个 owner）。"""
    try:
        import sqlite3

        import config

        con = sqlite3.connect(str(config.SESSION_DB))
        cur = con.cursor()
        cur.execute("DELETE FROM facts WHERE owner=?", (OWNER,))
        cur.execute("DELETE FROM messages WHERE session_id=?", (SID,))
        cur.execute("DELETE FROM meta WHERE key LIKE ?", (f"%{SID}%",))
        con.commit()
        con.close()
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=len(CASES))
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    cases = CASES[: args.n]

    if args.dry:
        for i, (kind, q, see) in enumerate(cases, 1):
            print(f"   {i:2d}. [{kind}] {q}   ← {see}")
        return 0

    import simple_agent.agent as A

    _cleanup()
    answers: list[str] = []
    for i, (kind, q, see) in enumerate(cases, 1):
        try:
            r = A.react(q, history=[], session_id=SID, owner=OWNER)
            text = "".join(str(x) for x in r["answer_stream"]).strip()
        except Exception as exc:
            text = f"（失败：{exc}）"
        answers.append(text)
        print(f"   {i:2d}/{len(cases)} {q[:24]} → {text[:40]}")

    today = date.today().isoformat()
    lines = [
        "# 人判回归 · 30 条",
        "",
        f"> {today} 生成 · 由**人**判断，不用模型自评",
        "> 勾法：像她 ✅ / 合格但一般 ➖ / 不像或不好 ❌（直接在这份文档里改）",
        "",
        "| # | 场景 | 他说的话 | 她说的 | 像她 | 备注 |",
        "|---|---|---|---|---|---|",
    ]
    for i, ((kind, q, _see), a) in enumerate(zip(cases, answers), 1):
        cell = str(a).replace("|", "／").replace("\n", "<br>")
        lines.append(f"| {i} | {kind} | {q} | {cell} |  |  |")
    lines += [
        "",
        "## 判完之后",
        "",
        "把 ❌ 的编号告诉我，我去看那几条的提示词/机制；",
        "✅ 超过 24 条（80%）就算这一版过关。",
        "",
        "看完可以直接删掉这份文档 —— 它只是这一轮的快照。",
    ]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"   已写入 {OUT}")
    _cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
