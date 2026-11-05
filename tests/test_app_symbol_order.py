"""静态检查：app.py 里有没有"先用后定义"。

为什么单为这个写测试：`_worth_remembering` 这个 bug 在生产里活了很久——
第 1582 行调用、第 1628 行才定义，Streamlit 顺序执行脚本 → 每轮 NameError →
被 `except` 吞掉 → **长期记忆一条都没写进去**，页面上却什么都不显示。

这种 bug AppTest 抓不到、单元测试抓不到、`py_compile` 也抓不到，
只有"看模块级名字的顺序"才抓得到。所以把它变成一个测试。

    python -m unittest tests.test_app_symbol_order -v
"""
from __future__ import annotations

import ast
import builtins
import pathlib
import unittest

APP = pathlib.Path(__file__).resolve().parents[1] / "app.py"
MAGIC = {"__file__", "__name__", "__doc__", "__package__", "__spec__", "__loader__"}
ALLOWED = set(dir(builtins)) | MAGIC


class _ModuleScope(ast.NodeVisitor):
    """只收集**模块级**的名字定义与使用；函数体里的不算（那是运行期的事）。"""

    def __init__(self) -> None:
        self.defs: dict[str, int] = {}
        self.uses: list[tuple[int, str]] = []

    # ---- 定义：任何赋值目标 ----
    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.uses.append((node.lineno, node.id))
        else:
            self.defs.setdefault(node.id, node.lineno)

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            self.defs.setdefault((a.asname or a.name).split(".")[0], node.lineno)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for a in node.names:
            if a.name != "*":
                self.defs.setdefault(a.asname or a.name, node.lineno)

    # ---- 不进入函数 / 类 / lambda 体 ----
    def _def_only(self, node) -> None:
        self.defs.setdefault(node.name, node.lineno)
        for d in getattr(node, "decorator_list", []):
            self.visit(d)
        for d in getattr(node.args, "defaults", []) if hasattr(node, "args") else []:
            self.visit(d)

    def visit_FunctionDef(self, node) -> None:
        self._def_only(node)

    def visit_AsyncFunctionDef(self, node) -> None:
        self._def_only(node)

    def visit_ClassDef(self, node) -> None:
        self.defs.setdefault(node.name, node.lineno)
        for b in node.bases:
            self.visit(b)

    def visit_Lambda(self, node) -> None:
        return

    # `except E as exc:` 的 exc 不是 Name 节点，是字符串
    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is not None:
            self.visit(node.type)
        if node.name:
            self.defs.setdefault(node.name, node.lineno)
        for stmt in node.body:
            self.visit(stmt)

    # 推导式是独立作用域：里面 `for w in ...` 的 w 只在推导式内部有效，
    # 而 AST 里 elt 排在 target 前面，硬比行号会冤枉出"先用后定义"。
    # 这里只检查推导式的外层可迭代表达式，不检查它的内部。
    def _comp(self, node) -> None:
        for gen in node.generators:
            self.visit(gen.iter)

    visit_ListComp = _comp
    visit_SetComp = _comp
    visit_GeneratorExp = _comp
    visit_DictComp = _comp


def module_level_violations(path: pathlib.Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    scan = _ModuleScope()
    for node in tree.body:
        scan.visit(node)
    bad = []
    for line, name in sorted(scan.uses):
        if name in ALLOWED:
            continue
        at = scan.defs.get(name)
        if at is None:
            bad.append(f"第 {line} 行用了 {name}，但整个模块从没定义过它")
        elif at > line:
            bad.append(f"第 {line} 行用了 {name}，它的定义在第 {at} 行（先用后定义）")
    return bad


class SymbolOrderTest(unittest.TestCase):
    def test_no_use_before_definition_in_app(self):
        bad = module_level_violations(APP)
        self.assertEqual(
            [], bad,
            "app.py 里存在模块级'先用后定义'，Streamlit 会执行到一半 NameError：\n  "
            + "\n  ".join(bad),
        )


if __name__ == "__main__":
    unittest.main()
