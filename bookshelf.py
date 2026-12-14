"""她会读书：全书分章、每次读一章、写笔记、记住进度。

目录
    books/            你放书的地方（txt / md / pdf / docx / epub）
    data/books/<id>/  解析后的章节正文（ch001.txt…）+ meta.json

对外
    ingest(path)                    解析一本书 → 分章
    scan_books()                    扫描 books/，新书自动拆章入库
    list_books()                    书单（含进度）
    read_chapter(book_id, idx=None) 读一章并写笔记（返回结果）
    recent_notes(n=8)               最近读的笔记
"""

from __future__ import annotations
import json_store

import json
import os
import re
import time
from datetime import date
from pathlib import Path

import config

BASE = config.BASE_DIR
BOOKS_DIR = BASE / "books"
LIB_DIR = Path(config.DATA_DIR) / "books" if hasattr(config, "DATA_DIR") else BASE / "data" / "books"
INDEX_FILE = BASE / "books_index.json"
NOTES_COLLECTION = "xilian_book_notes"
CHAPTER_TARGET = 7000      # 每章大约多少字
MAX_CHAPTER_CHARS = 9000   # 单章交给模型的上限
SUPPORTED_BOOK_EXTS = {".txt", ".md", ".pdf", ".docx", ".epub"}

# 自动扫描：同一进程里 5 秒内不重复扫目录；拆失败的文件记住大小，避免每次重跑都重试
_SCAN_CACHE = {"at": 0.0, "result": None}
_SCAN_TTL = 5.0
_SCAN_FAILED: dict[str, int] = {}

_CHAPTER_PAT = re.compile(
    r"(?m)^[ \t]*(第[一二三四五六七八九十百千零〇\d]{1,6}[章回节篇]|Chapter\s+\d+|CHAPTER\s+\d+|卷[一二三四五六七八九十]+)[^\n]{0,30}$"
)


def _library_dir() -> Path:
    d = Path(LIB_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_index() -> dict:
    try:
        if INDEX_FILE.is_file():
            return json.loads(INDEX_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"books": {}}


def _save_index(data: dict) -> None:
    try:
        json_store.save(INDEX_FILE, data)
    except Exception:
        pass


def _clean_title(name: str) -> str:
    """书名清洗：去掉各种下载站尾巴、星号、超长括号。"""
    import re as _re

    s = str(name or "").strip()
    s = _re.sub(r"[（(][^）)]{25,}[）)]", "", s)      # 超长括号（下载站信息）
    s = _re.sub(r"\[.*?\]", "", s)                  # 方括号
    s = s.replace("*", "").replace("_", " ")
    s = _re.sub(r"\s{2,}", " ", s).strip(" .-")
    for ext in (".txt", ".pdf", ".docx", ".md", ".epub"):
        if s.lower().endswith(ext):
            s = s[: -len(ext)].strip()
    return s[:60] or "未命名"


def _clean_text(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_chapters(text: str) -> list[tuple[str, str]]:
    """按"第X章/Chapter N"切；EPUB 按章节文件切；都不行才按字数硬切。"""
    raw_text = text or ""
    # EPUB：每个 xhtml 文件通常是一章，但也混着封面/推荐语/版权页
    if "【§EPUB§】" in raw_text:
        import re as _re

        _CSS = _re.compile(r"[@.#][a-zA-Z-]+\s*\{|padding|margin|font-size|\{\s*\}")

        def _title_of(body: str, idx: int) -> str:
            for ln in body.splitlines():
                s = ln.strip()
                if not s or len(s) > 30 or _CSS.search(s):
                    continue
                if s in ("Cover", "无标题", "目录", "Contents", "Title Page", "版权页"):
                    continue
                return s
            return f"第{idx}章"

        parts: list[tuple[str, str]] = []
        pending = ""
        for seg in raw_text.split("【§EPUB§】"):
            body = _clean_text(seg)
            # 去掉 CSS 残渣行
            body = "\n".join(ln for ln in body.splitlines() if not _CSS.search(ln)).strip()
            if len(body) < 60:
                continue
            _head = body.splitlines()[0] if body.splitlines() else ""
            if len(body) < 1400 and any(k in body[:120] + _head for k in ("文库", "推荐序", "译者", "总序", "名家")):
                continue
            # 开头几段里，短且标题像人名的（推荐语署名）也跳过
            if len(parts) < 6 and len(body) < 1300 and len(_head) <= 14:
                continue
            # 太碎（封面语、单行推荐）→ 攒着并到下一章
            if len(body) < 800:
                pending = (pending + "\n\n" + body).strip() if pending else body
                if len(pending) < 800:
                    continue
                body, pending = pending, ""
            elif pending:
                body = pending + "\n\n" + body
                pending = ""
            parts.append((_title_of(body, len(parts) + 1)[:40], body))

        if pending:
            if parts:
                parts[-1] = (parts[-1][0], parts[-1][1] + "\n\n" + pending)
            else:
                parts.append((_title_of(pending, 1), pending))

        if len(parts) >= 2:
            # 同名章节自动编号（EPUB 里常见每章都用书名当标题）
            seen: dict[str, int] = {}
            numbered = []
            for name, body in parts:
                seen[name] = seen.get(name, 0) + 1
                if seen[name] > 1:
                    name = f"{name} ({seen[name]})"
                numbered.append((name[:40], body))
            return numbered

    text = _clean_text(text)
    by_titles = _split_by_titles(text)
    if len(by_titles) >= 4:
        return by_titles

    marks = [m.start() for m in _CHAPTER_PAT.finditer(text)]
    parts: list[tuple[str, str]] = []

    if len(marks) >= 3:
        for i, start in enumerate(marks):
            end = marks[i + 1] if i + 1 < len(marks) else len(text)
            head = text[start : text.find("\n", start) if "\n" in text[start:] else start + 40]
            title = re.sub(r"\s+", " ", head).strip()[:40] or f"第{i + 1}章"
            parts.append((title, text[start:end].strip()))
        # 开头若有前言，并入第一章前面
        if marks[0] > 200:
            preface = text[: marks[0]].strip()
            if preface:
                parts[0] = (parts[0][0], preface + "\n\n" + parts[0][1])
        return parts

    # 没有章节标记：按字数切
    total = len(text)
    if total <= CHAPTER_TARGET:
        return [("全文", text)]
    idx = 1
    pos = 0
    while pos < total:
        chunk = text[pos : pos + CHAPTER_TARGET]
        # 尽量在句号处断开
        cut = max(chunk.rfind("。"), chunk.rfind("\n"))
        if cut > CHAPTER_TARGET * 0.6:
            chunk = chunk[: cut + 1]
        parts.append((f"第{idx}段", chunk.strip()))
        pos += len(chunk)
        idx += 1
    return parts


def _split_by_titles(text: str) -> list[tuple[str, str]]:
    """目录 + 纯标题型：先用开头短行当"章名清单"，再在正文里找同名行切分。"""
    import re as _re

    lines = text.split("\n")
    head = "\n".join(lines[:120])
    title_re = _re.compile(r"^[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9 ·]{1,13}$")

    # 1) 开头里的短行，出现 >=5 次才算目录
    cands: list[str] = []
    for raw in head.splitlines():
        s = raw.strip()
        if title_re.match(s) and 2 <= len(s) <= 14 and s not in cands:
            cands.append(s)
    if len(cands) < 5:
        return []

    # 2) 每个候选，找它在全文里的"第二次出现"（第一次是目录）
    import re as _re2

    marks: list[tuple[int, str]] = []
    for name in cands:
        pattern = _re2.compile(r"(?m)^\s*" + _re2.escape(name) + r"\s*$")
        hits = [m.start() for m in pattern.finditer(text)]
        if len(hits) >= 2:
            marks.append((hits[1], name))

    if len(marks) < 4:
        return []

    marks.sort()
    # 目录之后的正文起点
    start0 = marks[0][0]
    parts: list[tuple[str, str]] = []
    for i, (pos, name) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        body = text[pos:end].strip()
        if len(body) < 200:      # 太短的当作误判，跳过
            continue
        parts.append((name, body))
    return parts


def _book_id(path: Path) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "_", Path(path).stem)[:40] or f"book_{int(time.time())}"


def ingest(path: str | Path) -> dict:
    """解析一本书并分章落盘。"""
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "error": f"找不到文件：{p}"}

    raw = p.read_bytes()
    import file_reader

    parsed = file_reader.extract(p.name, raw, max_chars=None, max_pages=None)
    if not parsed.get("ok"):
        return {"ok": False, "error": parsed.get("error") or "解析失败"}

    text = parsed.get("text") or ""
    if len(text) < 500:
        return {"ok": False, "error": f"抽出来的字太少（{len(text)} 字），可能是扫描版"}

    book_id = _book_id(p)
    book_dir = _library_dir() / book_id
    if book_dir.exists():
        import shutil

        shutil.rmtree(book_dir, ignore_errors=True)
    book_dir.mkdir(parents=True, exist_ok=True)

    chapters = split_chapters(text)
    try:
        stat = p.stat()
        source_size = stat.st_size
        source_mtime = stat.st_mtime
    except OSError:
        source_size = 0
        source_mtime = 0
    meta = {
        "id": book_id,
        "title": _clean_title(parsed.get("name") or p.stem),
        "source": str(p.resolve()),
        "source_size": source_size,
        "source_mtime": source_mtime,
        "chars": len(text),
        "created": time.strftime("%Y-%m-%d %H:%M"),
        "chapters": [],
    }
    for i, (title, body) in enumerate(chapters, 1):
        fname = f"ch{i:03d}.txt"
        (book_dir / fname).write_text(body, encoding="utf-8")
        meta["chapters"].append(
            {"idx": i, "title": title[:40], "chars": len(body), "file": fname, "read": False}
        )

    data = _load_index()
    data["books"][book_id] = meta
    _save_index(data)
    return {"ok": True, "book": meta}


def scan_books(force: bool = False) -> dict:
    """扫描 books/：新文件自动拆章入库；已经在书单里的跳过。

    返回 {"ingested": [...], "errors": [...], "skipped": n}。
    拆失败的文件按“路径 + 大小”记住，避免每次页面重跑都重试。
    """
    now = time.time()
    if (
        not force
        and _SCAN_CACHE["result"] is not None
        and now - float(_SCAN_CACHE["at"] or 0) < _SCAN_TTL
    ):
        return dict(_SCAN_CACHE["result"])

    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    data = _load_index()
    books = data.get("books") or {}
    known_ids = set(books)
    known_sources = set()
    for meta in books.values():
        src = str(meta.get("source") or "")
        if src:
            known_sources.add(os.path.normcase(str(Path(src).resolve())))

    try:
        files = sorted(
            p
            for p in BOOKS_DIR.iterdir()
            if p.is_file()
            and p.suffix.lower() in SUPPORTED_BOOK_EXTS
            and not p.name.startswith((".", "~$"))
        )
    except OSError:
        files = []

    ingested: list[dict] = []
    errors: list[dict] = []
    skipped = 0
    for p in files:
        try:
            size = p.stat().st_size
        except OSError:
            continue
        key = os.path.normcase(str(p.resolve()))
        book_id = _book_id(p)
        if key in known_sources or book_id in known_ids:
            skipped += 1
            continue
        if _SCAN_FAILED.get(key) == size:
            skipped += 1
            continue

        result = ingest(p)
        if result.get("ok"):
            ingested.append(result["book"])
            known_ids.add(book_id)
            known_sources.add(key)
            _SCAN_FAILED.pop(key, None)
        else:
            errors.append({"file": p.name, "error": result.get("error") or "解析失败"})
            _SCAN_FAILED[key] = size

    result = {"ingested": ingested, "errors": errors, "skipped": skipped}
    _SCAN_CACHE["at"] = now
    _SCAN_CACHE["result"] = result
    return dict(result)


def list_books() -> list[dict]:
    data = _load_index()
    out = []
    for meta in (data.get("books") or {}).values():
        chapters = meta.get("chapters") or []
        done = sum(1 for c in chapters if c.get("read"))
        total = len(chapters)
        out.append(
            {
                **{k: v for k, v in meta.items() if k != "chapters"},
                "total": total,
                "done": done,
                "percent": round(done / total * 100) if total else 0,
            }
        )
    out.sort(key=lambda x: x.get("created") or "", reverse=True)
    return out


def _chapter_path(meta: dict, idx: int) -> Path | None:
    for ch in meta.get("chapters") or []:
        if int(ch.get("idx")) == int(idx):
            p = _library_dir() / meta["id"] / ch["file"]
            return p if p.is_file() else None
    return None


def passage(book_id: str, idx: int | None = None) -> dict:
    """只读地取一章正文（供“念念书 / 念一段”用），不写笔记、不推进度。

    返回 {"ok": True, "book": 书名, "chapter": 章标题, "idx": int, "text": 前 N 字}
    找不到就 {"ok": False, "error": ...}。这是给模型“手里有原文”的途径；没有原文就老
    实说没有，别凭记忆编。
    """
    data = _load_index()
    meta = (data.get("books") or {}).get(book_id)
    if not meta:
        return {"ok": False, "error": "没有这本书"}
    chapters = meta.get("chapters") or []
    total = len(chapters)
    if idx is None:
        done = [c for c in chapters if c.get("read")]
        idx = int(done[-1]["idx"]) if done else 1
    # 只允许念“已读/正在读”的章：1..len 之外算坏号，超过 done+1 算没读到
    if not (1 <= int(idx) <= total):
        return {"ok": False, "reason": "bad_idx"}
    done = [c for c in chapters if c.get("read")]
    last_done = int(done[-1]["idx"]) if done else 0
    if int(idx) > last_done + 1:
        return {"ok": False, "reason": "not_read", "done": last_done}
    path = _chapter_path(meta, idx)
    if path is None:
        return {"ok": False, "error": f"找不到第 {idx} 章"}
    chapter = next(
        (c for c in chapters if int(c.get("idx")) == int(idx)),
        {"title": f"第{idx}章"},
    )
    text = path.read_text(encoding="utf-8")[:MAX_CHAPTER_CHARS]
    return {
        "ok": True,
        "book": meta.get("title"),
        "chapter": chapter.get("title"),
        "idx": int(idx),
        "text": text,
    }


VIEW_PROMPT = """你在读《{book}》的「{chapter}」。下面是这一章的内容。

请写下**你自己**读完这一章之后的想法，三条要求：
1. 第一人称、口语、像在跟人说话，不要摘要腔（禁止用「本章」「书中」「作者认为」开头）
2. 写你的判断、或你被打动的地方，60~120 字，两三句就够
3. 不抄原句、不复述情节

如果这一章里有**你还没想明白的地方**（一个说法、一个疑问、一件想不通的事），
在最后另起一行写：想问：<一句话>
没有就不用写，超过一行不算。

只输出这段想法（和可能的一行「想问：」），不要标题、不要解释。

正文：
{text}
"""


NOTE_PROMPT = """你今晚在读《{book}》{chapter}。

下面是这一章的内容（可能被截断）：
{text}

请按你的方式写一张读书笔记，严格三段：

要点：这一章讲了什么（两三句，60 字以内）
划线：「…」——从这一章里原样抄一句你最想画下来的话（20~40 字）
感想：你自己的话（30 字以内，可以说喜欢、疑惑、想到什么）

直接输出这三段，不要别的。"""


def read_chapter(book_id: str, idx: int | None = None, notify=None) -> dict:
    """读一章并写笔记。idx 为空则读"下一章"。"""
    data = _load_index()
    meta = (data.get("books") or {}).get(book_id)
    if not meta:
        return {"ok": False, "error": "没有这本书"}

    chapters = meta.get("chapters") or []
    if idx is None:
        nxt = next((c for c in chapters if not c.get("read")), None)
        if not nxt:
            return {"ok": False, "skipped": "finished", "hint": "这本已经读完啦"}
        idx = int(nxt["idx"])

    path = _chapter_path(meta, idx)
    if path is None:
        return {"ok": False, "error": f"找不到第 {idx} 章"}

    text = path.read_text(encoding="utf-8")[:MAX_CHAPTER_CHARS]
    chapter = next((c for c in chapters if int(c.get("idx")) == int(idx)), {"title": f"第{idx}章"})

    from simple_agent.agent import plain_completion

    note = plain_completion(
        NOTE_PROMPT.format(book=meta.get("title"), chapter=chapter.get("title"), text=text),
        temperature=0.7,
        max_tokens=700,
    ).strip()
    if not note:
        return {"ok": False, "error": "笔记生成失败（模型没返回）"}

    try:
        import chromadb

        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection(NOTES_COLLECTION, embedding_function=ZhEmbeddingFunction())
        doc = f"【她读的书】《{meta.get('title')}》{chapter.get('title')}\n{note}"
        col.add(
            ids=[f"book_{book_id}_{int(idx):03d}_{int(time.time())}"],
            documents=[doc],
            metadatas=[
                {
                    "book": str(meta.get("title"))[:60],
                    "chapter": str(chapter.get("title"))[:40],
                    "idx": int(idx),
                    "day": date.today().isoformat(),
                }
            ],
        )
    except Exception:
        pass


    # ---- 她的看法：单独存一份（xilian_book_view），不进人设 ----
    try:
        _view = ""
        if not (chapter.get("view") or "").strip():
            _view = plain_completion(
                VIEW_PROMPT.format(
                    book=meta.get("title"), chapter=chapter.get("title"), text=text
                ),
                temperature=0.6,
                max_tokens=320,
            ).strip()
            # 顺手记下她没想明白的地方（她自己攒的疑问）
            try:
                _q = ""
                for _line in _view.splitlines():
                    _s = _line.strip()
                    if _s.startswith("想问：") or _s.startswith("想问:"):
                        _q = _s.split("：", 1)[-1].split(":", 1)[-1].strip()
                        break
                if _q:
                    import her_wants as _hwb

                    _hwb.add(
                        _q[:60],
                        f"读《{meta.get('title')}》{chapter.get('title')}时",
                        "没想明白",
                    )
                    _view = "\n".join(
                        x for x in _view.splitlines() if not x.strip().startswith("想问")
                    ).strip()
            except Exception:
                pass

            # 质量闸：摘要腔/第三人称开头 → 重写一次
            _bad_starts = ("本章", "书中", "作者", "这个故事", "这一章", "本文")
            if _view and _view.startswith(_bad_starts):
                _view = plain_completion(
                    VIEW_PROMPT.format(
                        book=meta.get("title"), chapter=chapter.get("title"), text=text
                    )
                    + "\n\n提醒：上一版写成了摘要。这次只用「人家/我」讲你自己的感受，"
                    "开头不要出现「本章/书中/作者」。",
                    temperature=0.65,
                    max_tokens=320,
                ).strip()
            if _view:
                chapter["view"] = _view
                try:
                    import book_ask as _baq

                    _baq.queue(str(meta.get("title") or ""), str(chapter.get("title") or ""), _view)
                except Exception:
                    pass
                chapter["view_at"] = time.strftime("%Y-%m-%d %H:%M")
                try:
                    import chromadb

                    from zh_embedding import ZhEmbeddingFunction

                    _client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
                    _col = _client.get_or_create_collection(
                        "xilian_book_view", embedding_function=ZhEmbeddingFunction()
                    )
                    _id = f"bv_{book_id}_{int(idx):03d}"
                    _doc = (
                        f"《{meta.get('title')}》{chapter.get('title')}"
                        f"（她自己的看法）\n{_view}"
                    )
                    _col.upsert(
                        ids=[_id],
                        documents=[_doc],
                        metadatas=[
                            {
                                "book": str(meta.get("title"))[:60],
                                "chapter": str(chapter.get("title"))[:40],
                                "idx": int(idx),
                                "day": date.today().isoformat(),
                                "source": "chapter_view",
                            }
                        ],
                    )
                except Exception:
                    pass
    except Exception:
        _view = ""
    chapter["read"] = True
    chapter["read_at"] = time.strftime("%Y-%m-%d %H:%M")
    chapter["note"] = note
    meta["chapters"] = chapters
    data["books"][book_id] = meta
    _save_index(data)

    # 读完之后：看她有没有因此生出新的兴趣（记为她的偏好）
    try:
        import self_memory as _selfmem

        _interest = _selfmem.maybe_extract_interest(note, source=f"{meta.get('title')}·{chapter.get('title')}")
        if _interest:
            chapter["interest"] = _interest.get("text")
            # 刚才已经存过盘了，这里补存一次，把兴趣写进章节记录
            _data2 = _load_index()
            _meta2 = (_data2.get("books") or {}).get(book_id) or meta
            for _c in (_meta2.get("chapters") or []):
                if int(_c.get("idx")) == int(idx):
                    _c["interest"] = _interest.get("text")
            _data2["books"][book_id] = _meta2
            _save_index(_data2)
    except Exception:
        pass

    if notify:
        try:
            notify(f"人家读完《{meta.get('title')}》{chapter.get('title')}啦")
        except Exception:
            pass

    return {
        "ok": True,
        "book": meta.get("title"),
        "chapter": chapter.get("title"),
        "idx": idx,
        "note": note,
        "interest": chapter.get("interest") or "",
        "progress": f"{sum(1 for c in chapters if c.get('read'))}/{len(chapters)}",
    }


def recent_notes(n: int = 8) -> list[str]:
    try:
        import chromadb

        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
        col = client.get_or_create_collection(NOTES_COLLECTION, embedding_function=ZhEmbeddingFunction())
        got = col.get(include=["documents"])
        docs = [str(d or "") for d in (got.get("documents") or [])]
        return docs[-n:]
    except Exception:
        return []

REVIEW_PROMPT = """你刚读完了《{book}》。下面是你在每章留下的笔记（可能不全）：

{notes}

请写两段东西，严格按格式：

心得：这一整本书在你心里留下了什么（150~250 字，用你自己的语气；可以提到你最记得的片段、
      也可以说哪里没读懂；不要写书评腔、不要罗列章节）

观点：从这本书里长出的一两条你自己的看法（每条 30~60 字，用「我」的角度，像"我现在更愿意相信……"）。
      格式：每条单独一行，行首用一个短横线加空格，例如：
      - 我现在更愿意相信，问题本身比答案更值得留着。
"""


def write_review(book_id: str, notify=None) -> dict:
    """读完（或读了一部分）之后：写整本心得，并把她的新看法放进立场库。"""
    import json as _json

    data = _load_index()
    meta = (data.get("books") or {}).get(book_id)
    if not meta:
        return {"ok": False, "error": "没有这本书"}

    notes = [
        (c.get("note") or "").strip()
        for c in (meta.get("chapters") or [])
        if c.get("read") and (c.get("note") or "").strip()
    ]
    if not notes:
        return {"ok": False, "error": "还没有任何章节笔记，先读一两章吧"}

    joined = "\n\n".join(notes)[-6000:]
    from simple_agent.agent import plain_completion

    raw = plain_completion(
        REVIEW_PROMPT.format(book=meta.get("title"), notes=joined), temperature=0.8, max_tokens=900
    ).strip()
    if not raw:
        return {"ok": False, "error": "心得生成失败"}

    # 拆出心得与观点（容忍模型的各种排版）
    review, opinions = "", []
    try:
        in_points = False
        for line in raw.splitlines():
            s = line.strip()
            if not s:
                continue
            if s.startswith("心得"):
                review = s.split("：", 1)[-1].strip() or review
                in_points = False
                continue
            if s.startswith("观点"):
                in_points = True
                tail = s.split("：", 1)[-1].strip() if "：" in s else ""
                if tail and len(tail) > 8:
                    opinions.append(tail[:80])
                continue
            if in_points and (s.startswith("-") or s.startswith("·") or s.startswith("*")):
                item = s.lstrip("-·* ").strip()
                if len(item) > 8:
                    opinions.append(item[:80])
        if len(review) < 40:
            # 没有"心得："前缀时，取最长的一段作为心得
            chunks = [c.strip() for c in raw.split("\n\n") if c.strip()]
            review = max(chunks, key=len) if chunks else raw
            review = review.replace("心得：", "").strip()
    except Exception:
        pass
    if len(review) < 60:
        review = raw[:600]

    day = date.today().isoformat()
    try:
        import chromadb

        from zh_embedding import ZhEmbeddingFunction

        client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))

        # 1) 心得：存进读书笔记集合（标注 kind=summary）
        col = client.get_or_create_collection(NOTES_COLLECTION, embedding_function=ZhEmbeddingFunction())
        col.add(
            ids=[f"review_{book_id}_{int(time.time())}"],
            documents=[f"【她读完整本的心得】《{meta.get('title')}》\n{review}"],
            metadatas=[{"book": str(meta.get("title"))[:60], "kind": "summary", "day": day}],
        )

        # 2) 新看法：放进"她的立场"库 —— 这样才会真正影响她的判断
        if opinions:
            op_col = client.get_or_create_collection(
                "xilian_opinion", embedding_function=ZhEmbeddingFunction()
            )
            op_col.add(
                ids=[f"op_book_{book_id}_{i}_{int(time.time())}" for i in range(len(opinions))],
                documents=[f"【读《{meta.get('title')}》之后的看法】{o}" for o in opinions],
                metadatas=[
                    {"book": str(meta.get("title"))[:60], "source": "book", "day": day}
                    for _ in opinions
                ],
            )
    except Exception:
        pass

    meta["review"] = review
    meta["opinions"] = opinions
    meta["reviewed_at"] = time.strftime("%Y-%m-%d %H:%M")
    data["books"][book_id] = meta
    _save_index(data)

    if notify:
        try:
            notify(f"《{meta.get('title')}》人家读完啦，写了点想法")
        except Exception:
            pass

    return {"ok": True, "book": meta.get("title"), "review": review, "opinions": opinions}


def recent_review(book_id: str) -> str:
    data = _load_index()
    meta = (data.get("books") or {}).get(book_id) or {}
    return str(meta.get("review") or "")

# ---------------- 自动读书 ----------------
AUTO_DEFAULT = {"enabled": True, "hour": 21, "last": ""}


def auto_settings() -> dict:
    data = _load_index()
    cfg = dict(AUTO_DEFAULT)
    cfg.update(data.get("auto") or {})
    return cfg


def set_auto(enabled: bool | None = None, hour: int | None = None) -> dict:
    data = _load_index()
    cfg = auto_settings()
    if enabled is not None:
        cfg["enabled"] = bool(enabled)
    if hour is not None:
        cfg["hour"] = max(0, min(23, int(hour)))
    data["auto"] = cfg
    _save_index(data)
    return cfg


def current_book() -> dict | None:
    """正在读的那本：优先选**最近刚读过一章**的；都没有记录时取第一本没读完的。"""
    books = [b for b in list_books() if (b.get("total") or 0) > (b.get("done") or 0)]
    if not books:
        return None

    data = _load_index()
    def _last_read_at(b: dict) -> str:
        meta = (data.get("books") or {}).get(b.get("id")) or {}
        stamps = [str(c.get("read_at") or "") for c in (meta.get("chapters") or []) if c.get("read")]
        return max(stamps) if stamps else ""

    books.sort(key=_last_read_at, reverse=True)
    return books[0]


def auto_read_tick(notify=None) -> dict:
    """到点就读一章；一天只自动读一次。"""
    import time as _time

    cfg = auto_settings()
    if not cfg.get("enabled", True):
        return {"ok": False, "skipped": "disabled"}
    now = _time.localtime()
    if now.tm_hour < int(cfg.get("hour") or 21):
        return {"ok": False, "skipped": "not_yet"}
    today = date.today().isoformat()
    if cfg.get("last") == today:
        return {"ok": False, "skipped": "done_today"}

    book = current_book()
    if not book:
        return {"ok": False, "skipped": "no_book"}

    result = read_chapter(str(book.get("id")), notify=notify)
    if result.get("ok"):
        data = _load_index()
        cfg = auto_settings()
        cfg["last"] = today
        data["auto"] = cfg
        _save_index(data)
    return result


# ---------------- 共读讨论题 ----------------
QUESTION_PROMPT = """你刚和伙伴一起读完《{book}》{chapter}。

你这一章的笔记：
{note}

请给伙伴出 2~3 个**可以聊起来**的问题（不是考他，是真心好奇）：
- 每个问题单独一行，行首用「- 」；
- 一个问题 25 字以内；
- 可以问他的感受、他自己的经历、或者他和你想得不一样的地方。

直接输出问题列表，不要开场白。"""


def make_questions(book_id: str, idx: int | None = None) -> dict:
    """为某一章生成共读讨论题（默认最近读完的一章）。"""
    data = _load_index()
    meta = (data.get("books") or {}).get(book_id)
    if not meta:
        return {"ok": False, "error": "没有这本书"}
    chapters = meta.get("chapters") or []
    if idx is None:
        done = [c for c in chapters if c.get("read")]
        if not done:
            return {"ok": False, "error": "还没读过任何章节"}
        chapter = done[-1]
    else:
        chapter = next((c for c in chapters if int(c.get("idx")) == int(idx)), None)
        if not chapter:
            return {"ok": False, "error": "找不到这一章"}

    note = (chapter.get("note") or "").strip()
    if not note:
        return {"ok": False, "error": "这一章还没有笔记"}

    from simple_agent.agent import plain_completion

    raw = plain_completion(
        QUESTION_PROMPT.format(book=meta.get("title"), chapter=chapter.get("title"), note=note[:1200]),
        temperature=0.85,
        max_tokens=400,
    ).strip()
    questions = []
    for line in (raw or "").splitlines():
        s = line.strip()
        if s.startswith(("-", "·", "*")):
            q = s.lstrip("-·* ").strip()
            if len(q) > 6:
                questions.append(q[:80])
    if not questions:
        return {"ok": False, "error": "没生成出问题"}

    chapter["questions"] = questions
    meta["chapters"] = chapters
    meta["co_read_at"] = time.strftime("%Y-%m-%d %H:%M")
    data["books"][book_id] = meta
    _save_index(data)
    return {"ok": True, "book": meta.get("title"), "chapter": chapter.get("title"), "questions": questions}


def current_questions() -> list[str]:
    """最近一次共读的问题（给聊天用）。"""
    data = _load_index()
    for meta in (data.get("books") or {}).values():
        for ch in reversed(meta.get("chapters") or []):
            qs = ch.get("questions") or []
            if qs:
                return list(qs)
    return []


def mark_user_read(book_id: str, idx: int | None = None) -> dict:
    """标记"伙伴也读完这一章了"，然后出讨论题。"""
    data = _load_index()
    meta = (data.get("books") or {}).get(book_id)
    if not meta:
        return {"ok": False, "error": "没有这本书"}
    chapters = meta.get("chapters") or []
    if idx is None:
        done = [c for c in chapters if c.get("read")]
        if not done:
            return {"ok": False, "error": "她还没读任何章节"}
        idx = int(done[-1]["idx"])
    for c in chapters:
        if int(c.get("idx")) == int(idx):
            c["user_read"] = True
            c["user_read_at"] = time.strftime("%Y-%m-%d %H:%M")
    meta["chapters"] = chapters
    data["books"][book_id] = meta
    _save_index(data)
    return make_questions(book_id, idx)


_ALL_TEXT_CACHE: dict = {"stamp": None, "text": ""}


def all_text() -> str:
    """所有已入库章节的正文拼起来（给"引文核对"用，只读）。

    一本书几十章、每章几千字，所以读一次就缓存；books_index.json 变了才重读。
    """
    try:
        stamp = INDEX_FILE.stat().st_mtime
    except OSError:
        stamp = None
    if _ALL_TEXT_CACHE.get("stamp") == stamp and _ALL_TEXT_CACHE.get("text"):
        return _ALL_TEXT_CACHE["text"]
    data = _load_index()
    parts: list[str] = []
    for meta in (data.get("books") or {}).values():
        for ch in meta.get("chapters") or []:
            path = _library_dir() / str(meta.get("id") or "") / str(ch.get("file") or "")
            if not path.is_file():
                continue
            try:
                parts.append(path.read_text(encoding="utf-8"))
            except Exception:
                continue
    text = "\n".join(parts)
    _ALL_TEXT_CACHE["stamp"] = stamp
    _ALL_TEXT_CACHE["text"] = text
    return text

