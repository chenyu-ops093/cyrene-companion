"""真实模型回放（隔离副本）：P1-H / P1-I / P1-J 的观察用，不写正式库。

用法：
    python scripts/eval/live_p1hij.py --case dream
    python scripts/eval/live_p1hij.py --case all --out test_sandbox_db/live_p1hij.md

每个 case 在 test_sandbox_db/live_<case>_xxxx/ 的独立副本里运行：
  · 独立 SQLite（副本自己的 sessions.db），独立 trace/状态文件
  · 不读正式 .env 文件本体，只把模型所需的键传进子进程
  · 关闭外部工具和后台判官；lore 场景额外复制一份 chroma_db（隔离副本，可写）
  · 模型：.env 里的 OPENAI_API_KEY / OPENAI_BASE_URL / MODEL / XILIAN_REPLY_MODEL
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CASES = ("dream", "correction", "lore", "privacy", "safety", "rhythm")
ASSETS = ("style.md", "principles_core.txt", "lore_self.txt", "lore_card.txt",
          "xilian_lore.txt", "lore_canon.md", "lore_lines.md", "lore_opinions.md")
MODEL_KEYS = ("OPENAI_API_KEY", "MINIMAX_API_KEY", "OPENAI_BASE_URL", "MODEL",
              "XILIAN_REPLY_MODEL", "OPENAI_PROXY", "SSL_CERT_FILE")


def _dotenv():
    out: dict[str, str] = {}
    p = ROOT / ".env"
    if not p.is_file():
        return out
    try:
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return out


def environment(memory_on: bool):
    keys = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "LANG",
            "LC_ALL", "USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "COMSPEC",
            "HF_HOME", "HUGGINGFACE_HUB_CACHE", "XDG_CACHE_HOME", "HF_ENDPOINT"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keys}
    d = _dotenv()
    for k in MODEL_KEYS:
        if d.get(k):
            env[k] = d[k]
    env.update(XILIAN_FAKE_STREAM="0", XILIAN_FAST_CHAT="0")
    if memory_on:
        env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    else:
        env.update(XILIAN_NO_EMBED="1", XILIAN_LONG_TERM_MEMORY="0",
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    return env


def sources():
    for pattern in ("*.py", "simple_agent/*.py"):
        yield from sorted(ROOT.glob(pattern))
    for name in ASSETS:
        p = ROOT / name
        if p.is_file():
            yield p


def run_case(case: str, timeout: int = 1800):
    parent = ROOT / "test_sandbox_db"
    parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"live_{case}_", dir=parent) as tmp:
        box = Path(tmp)
        (box / "simple_agent").mkdir()
        for f in sources():
            shutil.copyfile(f, box / f.relative_to(ROOT))
        if case == "lore":
            src = ROOT / "chroma_db"
            if src.is_dir():
                shutil.copytree(src, box / "chroma_db")
        worker = box / "_live_worker.py"
        shutil.copyfile(HERE / "live_p1hij_worker.py", worker)
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(worker), case]
        t0 = time.time()
        try:
            proc = subprocess.run(
                cmd, cwd=box, env=environment(memory_on=(case == "lore")), timeout=timeout,
                capture_output=True, encoding="utf8", errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {"case": case, "error": "timeout", "seconds": round(time.time() - t0, 1)}
        if proc.returncode or not (box / "result.json").is_file():
            tail = (proc.stderr or proc.stdout or "")[-1200:]
            return {"case": case, "error": f"rc={proc.returncode}: {tail}",
                    "seconds": round(time.time() - t0, 1)}
        res = json.loads((box / "result.json").read_text(encoding="utf-8"))
        res["case"] = case
        res["seconds"] = round(time.time() - t0, 1)
        return res


def _fmt_facts(facts):
    if not facts:
        return "（facts 表：空）"
    return "；".join(
        f"{it['key']}={it['value']}" + (f"[{it['origin']}]" if it.get("origin") else "")
        for it in facts
    )


def to_markdown(results):
    lines = ["# 真实模型回放 · P1-H / P1-I / P1-J", "",
             "隔离副本中的观察记录；模型原文，未做出口改写。", ""]
    for res in results:
        lines.append(f"## {res.get('case')}")
        if res.get("error"):
            lines.append(f"- 失败（{res.get('seconds', '?')}s）：{res.get('error')}")
            lines.append("")
            continue
        lines.append(f"- 用时 {res.get('seconds')}s")
        for key, val in res.items():
            if key in ("case", "seconds", "error") or not isinstance(val, dict):
                continue
            lines.append(f"### {key}")
            if val.get("facts") is not None:
                lines.append(f"- facts：{_fmt_facts(val.get('facts'))}")
            for t in val.get("turns", []):
                lines.append(f"- 伙伴：{t['q']}")
                lines.append(f"  昔涟（{t.get('sec')}s）：{t['a']}")
                ev = [e.get("event") + ((":" + str(e.get("kind") or e.get("mode") or e.get("level") or ""))) if (e.get("kind") or e.get("mode") or e.get("level")) else e.get("event") for e in t.get("events", [])]
                if ev:
                    lines.append(f"  事件：{', '.join(str(x) for x in ev)}")
            lines.append("")
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="all", choices=("all",) + CASES)
    ap.add_argument("--out", default=str(ROOT / "test_sandbox_db" / "live_p1hij.md"))
    ap.add_argument("--json", default=str(ROOT / "test_sandbox_db" / "live_p1hij.json"))
    args = ap.parse_args()
    todo = list(CASES) if args.case == "all" else [args.case]
    results = []
    for case in todo:
        print("运行", case, flush=True)
        res = run_case(case)
        if res.get("error"):
            print("  失败:", str(res["error"])[:300], flush=True)
        else:
            print("  完成", res.get("seconds"), "s", flush=True)
        results.append(res)
    out = Path(args.out)
    out.write_text(to_markdown(results), encoding="utf-8")
    Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print("写入", out)


if __name__ == "__main__":
    main()
