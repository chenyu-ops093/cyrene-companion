"""books/ 自动扫描拆章的离线测试。"""
from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import bookshelf


class ScanBooksTest(unittest.TestCase):
    def setUp(self):
        self.root = _ROOT / "test_sandbox_db" / "_bookshelf_scan_test"
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True)
        (self.root / "books").mkdir()
        self.old_books = bookshelf.BOOKS_DIR
        self.old_lib = bookshelf.LIB_DIR
        self.old_index = bookshelf.INDEX_FILE
        bookshelf.BOOKS_DIR = self.root / "books"
        bookshelf.LIB_DIR = self.root / "data" / "books"
        bookshelf.INDEX_FILE = self.root / "books_index.json"
        bookshelf._SCAN_CACHE = {"at": 0.0, "result": None}
        bookshelf._SCAN_FAILED.clear()

    def tearDown(self):
        bookshelf.BOOKS_DIR = self.old_books
        bookshelf.LIB_DIR = self.old_lib
        bookshelf.INDEX_FILE = self.old_index
        bookshelf._SCAN_CACHE = {"at": 0.0, "result": None}
        bookshelf._SCAN_FAILED.clear()
        shutil.rmtree(self.root, ignore_errors=True)

    def _write_book(self, name: str) -> Path:
        p = self.root / "books" / name
        body = "\n\n".join(
            f"第{i}章 标题{i}\n" + ("这是正文。" * 120) for i in (1, 2, 3)
        )
        p.write_text(body, encoding="utf-8")
        return p

    def test_new_book_is_split(self):
        self._write_book("book1.txt")
        result = bookshelf.scan_books(force=True)
        self.assertEqual(len(result["ingested"]), 1, result)
        book = result["ingested"][0]
        self.assertGreaterEqual(len(book["chapters"]), 3)
        self.assertTrue((bookshelf.LIB_DIR / book["id"] / "ch001.txt").is_file())
        self.assertEqual(len(bookshelf.list_books()), 1)

    def test_second_scan_skips_existing(self):
        self._write_book("book1.txt")
        bookshelf.scan_books(force=True)
        result = bookshelf.scan_books(force=True)
        self.assertEqual(result["ingested"], [])
        self.assertGreaterEqual(result["skipped"], 1)

    def test_add_second_book(self):
        self._write_book("book1.txt")
        bookshelf.scan_books(force=True)
        self._write_book("book2.txt")
        result = bookshelf.scan_books(force=True)
        self.assertEqual(len(result["ingested"]), 1)
        self.assertEqual(len(bookshelf.list_books()), 2)

    def test_bad_book_reports_once(self):
        (self.root / "books" / "bad.pdf").write_bytes(b"this is not a pdf")
        first = bookshelf.scan_books(force=True)
        self.assertTrue(first["errors"], first)
        second = bookshelf.scan_books(force=True)
        self.assertFalse(second["errors"], second)


if __name__ == "__main__":
    unittest.main()
