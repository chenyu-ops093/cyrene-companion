"""打包脚本失败路径测试：原子写 / sha256 自检 / dry-run 不落盘。

约定：全部离线，用 tmp_path 造小文件，不碰真实 dist/，不联网、不下载。
直接 import tools/_pack_common.py 里的 make_zip / write_sha256 / verify_sha256。

    python -m unittest tests.test_pack_failure -v
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

# ===== 路径补丁：让 tests/ 里能 import 根目录和 tools/ =====
import pathlib as _pathlib

_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
for _x in (str(_ROOT), str(_ROOT / "tools")):
    if _x not in sys.path:
        sys.path.insert(0, _x)
del _pathlib, _p
# ===== 补丁结束 =====

import _pack_common  # noqa: E402


class AtomicZipFailureTest(unittest.TestCase):
    """(a) zip 写一半抛异常 → 不残留 .part，不留半成品 zip。"""

    def test_write_aborts_leaves_no_partial(self):
        import tempfile
        import zipfile

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            src.mkdir()
            dist = Path(td) / "dist"
            dist.mkdir()
            (src / "a.txt").write_text("hello", encoding="utf-8")

            # 模拟 zip 写一半抛异常：把 ZipFile.write 换成会炸的函数
            original_write = zipfile.ZipFile.write

            def boom(self, filename, arcname=None, *args, **kwargs):
                raise OSError("disk full (模拟)")

            zipfile.ZipFile.write = boom
            try:
                with self.assertRaises(OSError):
                    _pack_common.make_zip(src, dist, "t", compresslevel=9, verbose=False)
            finally:
                zipfile.ZipFile.write = original_write

            # 断言：不残留 .part，不留半成品 zip，也不留 .sha256
            leftovers = [p.name for p in dist.iterdir()]
            self.assertEqual(leftovers, [], f"应无任何残留，实际：{leftovers}")


class Sha256VerifyTest(unittest.TestCase):
    """(b) sha256 与文件内容不符 → verify_sha256 必须报错。"""

    def test_verify_mismatch_raises(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            f = d / "x.zip"
            f.write_bytes(b"payload")
            # 写一个错误的 sha256（合法格式，但内容对不上）
            (d / "x.zip.sha256").write_text(
                "0000000000000000000000000000000000000000000000000000000000000000  x.zip\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError):
                _pack_common.verify_sha256(f)

    def test_verify_ok_passes(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            f = d / "x.zip"
            f.write_bytes(b"payload")
            _pack_common.write_sha256(f)
            # 不自爆即通过
            _pack_common.verify_sha256(f)

    def test_write_sha256_roundtrip(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            f = d / "x.zip"
            f.write_bytes(b"roundtrip")
            digest = _pack_common.write_sha256(f)
            self.assertEqual(_pack_common._read_digest(f), digest)
            # .sha256 文本格式保持不变：两空格 + 文件名 + 换行
            sha = (d / "x.zip.sha256").read_text(encoding="utf-8")
            self.assertEqual(sha, f"{digest}  x.zip\n")


class DryRunNoWriteTest(unittest.TestCase):
    """(c) --dry-run → dist/ 下不新增任何文件。"""

    def test_dry_run_writes_nothing(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            dist = Path(td) / "dist"
            dist.mkdir()

            # ---- 用 tmp 的 dist 目录替换脚本里的 DIST，跑 dry_run_report ----
            # 直接调用 dry_run_report（它只打印、绝不落盘），断言 dist 无变化
            src = Path(td) / "src"
            src.mkdir()
            (src / "a.txt").write_text("x", encoding="utf-8")

            before = set(p.name for p in dist.iterdir())
            _pack_common.dry_run_report(src, dist, "xilian", excluded=["fix_"])
            after = set(p.name for p in dist.iterdir())

            self.assertEqual(before, after, "dry-run 不应在 dist/ 下写任何文件")
            # 也绝不能留下 zip 或 .sha256 或 .part
            self.assertFalse(any(p.suffix in (".zip", ".sha256", ".part") for p in dist.iterdir()))


if __name__ == "__main__":
    unittest.main()
