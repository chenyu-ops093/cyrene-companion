"""P2-E 长期记忆质量评测（隔离副本；合成语料；不读正式数据）。

用法：
    python scripts/eval/p2e_memory_quality.py
    python scripts/eval/p2e_memory_quality.py --out test_sandbox_db/p2e_report.md --json test_sandbox_db/p2e_report.json

评测项：
  source       事实来源（dream/invented/user）写入与提示词标注、逐条来源判断
  stale        纠正后当前值进入提示词、旧值不再被召回；梦→现实确认更新来源
  cross        跨用户：别人的事实/提示不进我的提示词，我的事实也不进别人的
  imagination  梦/一起编的内容带来源标注，不会写成现实事实
  vecdiff      同一套合成记忆 + 探针：真实向量召回 vs 字词替身（命中率、跨用户泄漏）

每个子进程都是 test_sandbox_db/p2e_<case>_xxxx/ 下的独立副本与独立 SQLite；
vecdiff vector 用 --chroma 临时目录 + 本机缓存的 fastembed（不碰正式 chroma_db）。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import p1a  # noqa: E402  # 复用它的源码清单 / 沙盒约束

MODEL_KEYS = ("OPENAI_API_KEY", "MINIMAX_API_KEY", "OPENAI_BASE_URL", "MODEL",
              "XILIAN_REPLY_MODEL", "OPENAI_PROXY", "SSL_CERT_FILE")
CASES = ("source", "stale", "cross", "imagination", "vecdiff")


def environment(vector: bool, box: Path):
    keys = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "LANG",
            "LC_ALL", "USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "COMSPEC",
            "HF_HOME", "HUGGINGFACE_HUB_CACHE", "XDG_CACHE_HOME", "HF_ENDPOINT"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keys}
    if vector:
        # 不调用真实模型：不放 key；embedding 用本地缓存
        env.update(
            XILIAN_CHROMA_DIR=str(box / "chroma_p2e"),
            XILIAN_LONG_TERM_MEMORY="1",
            HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
            XILIAN_FAKE_STREAM="0", XILIAN_FAST_CHAT="0",
        )
    else:
        env.update(
            XILIAN_NO_EMBED="1", XILIAN_LONG_TERM_MEMORY="0",
            XILIAN_FAKE_STREAM="0", XILIAN_FAST_CHAT="0",
            HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
        )
    return env


def run_case(case: str, backend: str = "stub", timeout: int = 300):
    parent = ROOT / "test_sandbox_db"
    parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"p2e_{case}_", dir=parent) as tmp:
        box = Path(tmp)
        (box / "simple_agent").mkdir()
        for f in p1a.sources():
            shutil.copyfile(f, box / f.relative_to(ROOT))
        worker = box / "_p2e_worker.py"
        shutil.copyfile(HERE / "p2e_memory_quality_worker.py", worker)
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(worker), case, backend]
        vector = case == "vecdiff" and backend == "vector"
        try:
            proc = subprocess.run(
                cmd, cwd=box, env=environment(vector, box), timeout=timeout,
                capture_output=True, encoding="utf8", errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {"case": case, "backend": backend, "error": "timeout"}
        if proc.returncode or not (box / "result.json").is_file():
            tail = (proc.stderr or proc.stdout or "")[-1500:]
            return {"case": case, "backend": backend, "error": f"rc={proc.returncode}: {tail}"}
        res = json.loads((box / "result.json").read_text(encoding="utf-8"))
    res["case"] = case
    res["backend"] = backend
    return res


def to_markdown(results):
    lines = ["# P2-E 长期记忆质量评测报告", "",
             "隔离副本、合成语料、不读正式数据；vecdiff 的 vector 用本地缓存 fastembed + 临时 chroma。", ""]
    total = passed = 0
    for res in results:
        lines.append(f"## {res.get('case')} · {res.get('backend', 'stub')}")
        if res.get("error"):
            lines.append(f"- 失败：{res['error'][:600]}")
            lines.append("")
            used = failed = 0
        else:
            checks = res.get("checks") or []
            used = len(checks)
            failed = sum(1 for c in checks if not c["ok"])
            passed += res.get("passed", 0)
            total += res.get("total", used)
            lines.append(f"- 检查：{res.get('passed', 0)} / {res.get('total', used)}")
            for c in checks:
                mark = "PASS" if c["ok"] else "FAIL"
                lines.append(f"  - [{mark}] {c['name']}" + (f" — {c['detail']}" if c.get("detail") and not c["ok"] else ""))
            if "accuracy" in res:
                lines.append(f"- 召回命中：{res.get('accuracy')} / {res.get('probe_total')}；跨用户泄漏：{res.get('leak')}")
                lines.append(f"- 总体检查：{res.get('passed', 0)} / {res.get('total', used)}")
            lines.append("")
        lines.append(f"  （本题检查失败 {failed} 项）")
        lines.append("")
    vec = {r.get("backend"): r for r in results if r.get("case") == "vecdiff" and not r.get("error")}
    if "stub" in vec and "vector" in vec:
        lines.append("## 向量 vs 测试替身")
        lines.append(f"- 字词替身命中：{vec['stub'].get('accuracy')} / {vec['stub'].get('probe_total')}")
        lines.append(f"- 真实向量命中：{vec['vector'].get('accuracy')} / {vec['vector'].get('probe_total')}")
        lines.append(f"- 差值：{int(vec['vector'].get('accuracy', 0)) - int(vec['stub'].get('accuracy', 0)):+d}")
        sm = {p["probe"]: p["ok"] for p in vec["stub"].get("probes", [])}
        vm = {p["probe"]: p["ok"] for p in vec["vector"].get("probes", [])}
        for q in sm:
            if sm[q] != vm.get(q):
                lines.append(f"  - 不同：{q}（替身 {'命中' if sm[q] else '未命中'} / 向量 {'命中' if vm.get(q) else '未命中'}）")
        lines.append("")
    if total:
        lines.append(f"**总检查：{passed} / {total}**")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "test_sandbox_db" / "p2e_report.md"))
    ap.add_argument("--json", default=str(ROOT / "test_sandbox_db" / "p2e_report.json"))
    ap.add_argument("--case", default="all")
    args = ap.parse_args()
    todo = list(CASES) if args.case == "all" else [args.case]
    results = []
    for case in todo:
        backends = ("stub", "vector") if case == "vecdiff" else ("stub",)
        for b in backends:
            print("运行", case, b, flush=True)
            res = run_case(case, b)
            if res.get("error"):
                print("  失败:", str(res["error"])[:300], flush=True)
            else:
                print("  检查", res.get("passed"), "/", res.get("total"), flush=True)
            results.append(res)
    Path(args.out).write_text(to_markdown(results), encoding="utf-8")
    Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print("写入", args.out)


if __name__ == "__main__":
    main()
