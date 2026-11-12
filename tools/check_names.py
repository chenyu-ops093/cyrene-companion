"""找"用了但没定义"的名字（pyflakes 的极简替代）。

为什么需要
    context_builder.py 里用了 re.split 却忘了 import re，
    异常又被外层 except 吞掉 → 她的"今天吃了什么"整块消失，而且没人报错。
    编译不报错、测试没覆盖、日志也不响 —— 只有静态检查能抓到。

做法
    对每个 .py：收集所有 Load 的 Name，减去 模块级 import/def/class、函数参数、
    局部赋值、以及内建名。剩下的就是可疑项（可能真错，也可能是动态注入）。
"""

from __future__ import annotations

import ast
import builtins
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")

BUILTINS = set(dir(builtins))


def _defined(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                names.add((a.asname or a.name).split(".")[0])
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            names.add(n.id)
        elif isinstance(n, ast.arg):
            names.add(n.arg)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            names.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            names.update(n.names)
        elif isinstance(n, (ast.comprehension,)):
            for sub in ast.walk(n.target):
                if isinstance(sub, ast.Name):
                    names.add(sub.id)
        elif isinstance(n, ast.withitem) and n.optional_vars is not None:
            for sub in ast.walk(n.optional_vars):
                if isinstance(sub, ast.Name):
                    names.add(sub.id)
    return names


def check_file(path: Path) -> list[tuple[int, str]]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [(0, f"解析失败：{exc}")]
    defined = _defined(tree) | BUILTINS
    bad: dict[str, int] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            if n.id not in defined and n.id not in ("__file__", "__name__", "__doc__", "self", "cls"):
                bad.setdefault(n.id, n.lineno)
    return sorted(((ln, f"{name} 未定义/未导入") for name, ln in bad.items()))


def main() -> int:
    targets = [a for a in sys.argv[1:] if a.endswith(".py")]
    files = [ROOT / t for t in targets] if targets else sorted(ROOT.glob("*.py")) + sorted((ROOT / "tools").glob("*.py"))
    total = 0
    for f in files:
        hits = check_file(f)
        if hits:
            print(f"   {f.relative_to(ROOT)}")
            for ln, msg in hits:
                print(f"      L{ln}: {msg}")
            total += len(hits)
    print(f"   可疑 {total} 处（{len(files)} 个文件）")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
