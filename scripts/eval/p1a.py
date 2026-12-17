"""昔涟 P1-A 跨会话回归。主进程只读代码和报告，应用只在临时副本中导入。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CASES = {
    "long": "连续 100 轮与历史窗口",
    "gap": "七天后重逢与新会话",
    "preference": "跨会话偏好更新",
    "apology": "余冷、道歉与恢复",
    "tired": "疲倦时求助与状态过期",
    "promise": "约定、延期与兑现",
    "book": "跨会话共读与观点承接",
    "quiet": "平淡日常与追问频率",
    "failure": "生成失败、断流与一次性台词",
}
ASSETS = ("style.md", "principles_core.txt", "lore_self.txt", "lore_card.txt",
          "xilian_lore.txt", "lore_canon.md", "lore_lines.md", "lore_opinions.md")
SCHEMA = 1


def environment(live):
    keys = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "LANG",
            "LC_ALL", "USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "COMSPEC"}
    if live:
        keys.update({"OPENAI_API_KEY", "MINIMAX_API_KEY", "OPENAI_BASE_URL", "MODEL",
                     "XILIAN_REPLY_MODEL", "OPENAI_PROXY", "SSL_CERT_FILE"})
    env = {k: v for k, v in os.environ.items() if k.upper() in keys}
    env.update(XILIAN_NO_EMBED="1", XILIAN_LONG_TERM_MEMORY="0", XILIAN_FAKE_STREAM="0",
               XILIAN_FAST_CHAT="0", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    return env


def sources():
    for pattern in ("*.py", "simple_agent/*.py"):
        yield from sorted(ROOT.glob(pattern))
    for name in ASSETS:
        if (ROOT / name).is_file():
            yield ROOT / name


def run_case(name, live, files, deps):
    # 每个子进程是独立的 local 用户，避免 guest 模式影响冷淡、事实和承诺。
    parent = ROOT / "test_sandbox_db"
    parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="p1a_", dir=parent) as tmp:
        box = Path(tmp)
        (box / "simple_agent").mkdir()
        for f in files:
            shutil.copyfile(f, box / f.relative_to(ROOT))
        worker = box / "_p1a_worker.py"
        shutil.copyfile(HERE / "p1a_worker.py", worker)
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(worker), name,
               "live" if live else "offline", str(deps or "")]
        try:
            proc = subprocess.run(cmd, cwd=box, env=environment(live), timeout=1800 if live else 300,
                                  capture_output=True, encoding="utf8", errors="replace")
        except subprocess.TimeoutExpired:
            return {"error": "场景超时", "checks": [], "turns": []}
        if proc.returncode or not (box / "result.json").is_file():
            reason = (proc.stderr.strip().splitlines() or ["子进程未生成报告"])[-1]
            return {"error": reason[:240] if not live else "在线评测启动失败，请检查模型配置与依赖",
                    "checks": [], "turns": []}
        return json.loads((box / "result.json").read_text(encoding="utf8"))


def failed(case):
    if case.get("error") or not case.get("checks"):
        return {"运行失败"}
    return {c["name"] for c in case["checks"] if not c["ok"]}


def compare(current, previous):
    for key in ("schema", "mode", "suite", "model"):
        if current[key] != previous.get(key):
            raise ValueError("基线不兼容，字段不同 " + key)
    changes = []
    for name, row in current["cases"].items():
        if name not in previous["cases"]:
            raise ValueError("基线缺少场景 " + name)
        before = previous["cases"][name]
        for label in sorted(failed(row) - failed(before)):
            changes.append(f"新增失败 · {name} · {label}")
        if not row.get("error"):
            for label in sorted(failed(before) - failed(row)):
                changes.append(f"恢复 · {name} · {label}")
        for metric, value in row.get("metrics", {}).items():
            old = before.get("metrics", {}).get(metric)
            if old is not None and old != value:
                changes.append(f"{name} · {metric} {old} → {value}")
    return changes


def markdown(report):
    rows = report["cases"]
    checks = [c for row in rows.values() for c in row["checks"]]
    total = sum(len(r["turns"]) for r in rows.values())
    summary = (f"{len(rows)} 个场景 · {total} 轮 · {sum(c['ok'] for c in checks)}/{len(checks)} 项检查通过"
               f" · {sum(bool(r.get('error')) for r in rows.values())} 个运行错误")
    lines = ["# 昔涟跨会话评测", "", summary, "",
             "离线脚本提供模型输出。通过仅说明程序行为符合断言，不能证明人格自然。"
             if report["mode"] == "offline" else
             "使用真实模型。关键词检查只提供复核线索，请结合逐轮文本判断。故障场景始终模拟。",
             "", "会话与事实使用独立 SQLite，经历召回使用测试用字词匹配。未评测向量召回质量。",
             "", f"源码指纹 {report['source'][:12]} · {report['model']}", "",
             "|场景|轮次|通过 / 检查|结论|", "|---|---:|---:|---|"]
    for name, row in rows.items():
        checks = row["checks"]
        score = sum(c["ok"] for c in checks)
        lines.append(f"|{CASES[name]}|{len(row['turns'])}|{score} / {len(checks)}|"
                     f"{'需检查' if failed(row) else '通过'}|")
    if rows.get("preference", {}).get("metrics", {}).get("事实表仍含旧值"):
        lines += ["", "**待复核**　偏好更新后，原来的粉色与新的蓝色同时保留。"
                  "本场景验证新值能否传到下一次对话，尚未验证旧值是否失效。"]
    if "changes" in report:
        lines += ["", "## 基线对比", ""] + ["- " + s for s in report["changes"] or ["未发现变化"]]
    for name, row in rows.items():
        lines.extend(["", "## " + CASES[name], ""])
        if row.get("error"):
            lines.append(row["error"])
        for c in row["checks"]:
            lines.append(f"- {'通过' if c['ok'] else '**失败**'} · 第 {c['turn']} 轮 · {c['name']}")
        if row.get("metrics"):
            lines += ["", " / ".join(f"{k} {v}" for k, v in row["metrics"].items())]
        if row.get("review"):
            lines += ["", row["review"]]
        if row["turns"]:
            lines += ["", "逐轮样本（完整记录见 JSON）", ""]
            for t in row["turns"]:
                if len(row["turns"]) > 12 and t["n"] not in (1, 25, 50, 75, 100):
                    continue
                lines.append(f"- {t['at']} · 会话 {t['session']} · {t['status']} · {t['user']} → "
                             + t["answer"].replace("\n", " ")[:180])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, action="append", help="可重复指定，默认全部")
    parser.add_argument("--live", action="store_true", help="显式调用真实模型，可能产生费用")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--out", type=Path, help="输出文件前缀")
    parser.add_argument("--deps", type=Path, help="嵌入式 Python 额外的 site-packages 目录")
    args = parser.parse_args()
    mode = "live" if args.live else "offline"
    if args.deps and not args.deps.is_dir():
        parser.error("--deps 需要一个存在的目录")
    if args.live and not (os.getenv("OPENAI_API_KEY") or os.getenv("MINIMAX_API_KEY")):
        parser.error("在线模式需要在进程环境中设置 OPENAI_API_KEY 或 MINIMAX_API_KEY")
    files = list(sources())
    def digest(paths):
        h = hashlib.sha256()
        for f in paths:
            h.update(f.name.encode())
            h.update(f.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()
    prefix = args.out or ROOT / "test_sandbox_db" / ("p1a_" + mode)
    outputs = [prefix.with_suffix(ext) for ext in (".json", ".md")]
    if args.baseline and args.baseline.resolve() in [f.resolve() for f in outputs]:
        parser.error("输出不能覆盖基线，请调整 --out")
    report = dict(schema=SCHEMA, mode=mode, source=digest(files),
                  suite=digest([HERE / "p1a_worker.py"]),
                  model=(os.getenv("XILIAN_REPLY_MODEL") or os.getenv("MODEL") or "项目默认模型")
                  if args.live else "固定脚本", cases={})
    previous = None
    if args.baseline:
        try:
            previous = json.loads(args.baseline.read_text(encoding="utf8"))
            compare(report, previous)
            if not set(args.case or CASES).issubset(previous["cases"]):
                parser.error("基线未覆盖所选场景")
        except (OSError, KeyError, ValueError) as exc:
            parser.error(str(exc))
    for name in dict.fromkeys(args.case or CASES):
        print("运行", name, flush=True)
        row = run_case(name, args.live, files, args.deps.resolve() if args.deps else None)
        report["cases"][name] = row
        print("  ", row.get("error") or ", ".join(sorted(failed(row))) or "通过", flush=True)
    if previous:
        report["changes"] = compare(report, previous)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    outputs[0].write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    outputs[1].write_text(markdown(report), encoding="utf8")
    print(outputs[1])
    return int(any(failed(r) for r in report["cases"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
