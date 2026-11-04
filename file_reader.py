"""把"伙伴电脑上的文件"读成文字，交给昔涟看。

支持：txt / md / py / json / csv / log / jsonl / pdf / docx / xlsx
（老格式 .doc / .xls 不支持 —— 另存为新格式即可）

三条原则
1. **绝不吃满内存**：每种格式都有上限（页数 / 行数 / 字数），超了就截断并明确告知。
2. **失败也要说人话**：返回结构化结果，UI 上显示"为什么读不了"，不抛异常。
3. **不上传、不外发**：文件只在你本地解析成文本，随这一轮的提问发给模型。
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import config

MAX_CHARS = 400000   # 硬保护线；超过 2 万字的走分块摘要（见 doc_digest）        # 交给模型的最大字数（约 1 万汉字，够一次深度分析）
PREVIEW_CHARS = 800      # 界面上给用户看的预览
MAX_PDF_PAGES = 40
MAX_XLSX_ROWS = 300
MAX_XLSX_COLS = 20

TEXT_KINDS = {".txt", ".md", ".py", ".json", ".jsonl", ".csv", ".log", ".yml", ".yaml", ".toml", ".ini"}
_logger = config.get_logger()


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(encoding)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _trim(text: str, max_chars: int | None = MAX_CHARS) -> tuple[str, bool]:
    text = (text or "").strip()
    if max_chars and len(text) > max_chars:
        return text[:max_chars], True
    if not max_chars and len(text) > MAX_CHARS:
        return text, False   # 不限字数（读书用）
    return text, False


def _read_pdf(raw: bytes, max_pages: int | None = MAX_PDF_PAGES) -> tuple[str, str]:
    try:
        from pypdf import PdfReader
    except Exception as exc:
        return "", f"没装 pypdf，读不了 PDF（{exc}）"
    try:
        reader = PdfReader(io.BytesIO(raw))
        pages = []
        for index, page in enumerate(reader.pages[:(max_pages or len(reader.pages))], start=1):
            try:
                pages.append(f"【第 {index} 页】\n{(page.extract_text() or '').strip()}")
            except Exception:
                pages.append(f"【第 {index} 页】（这一页读不出来）")
        note = ""
        if max_pages and len(reader.pages) > max_pages:
            note = f"（只读了前 {max_pages} 页，共 {len(reader.pages)} 页）"
        return "\n\n".join(pages), note
    except Exception as exc:
        return "", f"PDF 解析失败：{exc}"


def _read_epub(raw: bytes) -> tuple[str, str]:
    """EPUB → 纯文本（按 spine 顺序拼接）。"""
    import io as _io
    import re as _re
    import zipfile
    from html import unescape

    try:
        zf = zipfile.ZipFile(_io.BytesIO(raw))
    except Exception as exc:
        return "", f"不是有效的 EPUB（{exc}）"

    with zf:
        # 1) container.xml 找 OPF
        opf_path = ""
        try:
            container = zf.read("META-INF/container.xml").decode("utf-8", "ignore")
            m = _re.search(r'full-path\s*=\s*"([^"]+)"', container)
            if m:
                opf_path = m.group(1)
        except Exception:
            pass
        if not opf_path:
            opf_path = next((n for n in zf.namelist() if n.lower().endswith(".opf")), "")
        if not opf_path:
            return "", "EPUB 里找不到 OPF（结构不完整）"

        base_dir = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
        try:
            opf = zf.read(opf_path).decode("utf-8", "ignore")
        except Exception as exc:
            return "", f"读不了 OPF（{exc}）"

        # 2) manifest: id → href
        hrefs: dict[str, str] = {}
        for tag in _re.findall(r"<item\b[^>]*>", opf, _re.I):
            mid = _re.search(r'id\s*=\s*"([^"]+)"', tag)
            mhref = _re.search(r'href\s*=\s*"([^"]+)"', tag)
            mtype = _re.search(r'media-type\s*=\s*"([^"]+)"', tag)
            if mid and mhref and (not mtype or "html" in mtype.group(1)):
                hrefs[mid.group(1)] = mhref.group(1)

        # 3) spine 顺序
        order = [i for i in _re.findall(r'<itemref\b[^>]*idref\s*=\s*"([^"]+)"', opf, _re.I)]

        chunks: list[str] = []
        for idref in order:
            href = hrefs.get(idref)
            if not href:
                continue
            path = href if href.startswith(base_dir) else base_dir + href
            try:
                html = zf.read(path).decode("utf-8", "ignore")
            except Exception:
                continue
            # 保留段落/标题换行
            html = _re.sub(r"(?i)<(br|/p|/div|/h[1-6]|/li)[^>]*>", "\n", html)
            text = _re.sub(r"(?s)<[^>]+>", "", html)
            text = unescape(text)
            text = _re.sub(r"[ \t\u3000]+", " ", text)
            text = _re.sub(r"\n{3,}", "\n\n", text).strip()
            if text:
                chunks.append(text)

    if not chunks:
        return "", "EPUB 里没有可读的文字（可能是图片书）"
    # 章节文件之间留标记，方便上层按"文件=章"切分
    joined = "\n\n【§EPUB§】\n\n".join(chunks)
    note = f"（EPUB，共 {len(chunks)} 个章节文件）"
    return joined, note


def _read_docx(raw: bytes) -> tuple[str, str]:
    try:
        import docx
    except Exception as exc:
        return "", f"没装 python-docx，读不了 Word（{exc}）"
    try:
        document = docx.Document(io.BytesIO(raw))
        parts: list[str] = []
        for paragraph in document.paragraphs:
            text = (paragraph.text or "").strip()
            if text:
                parts.append(text)
        for t_index, table in enumerate(document.tables, start=1):
            parts.append(f"【表格 {t_index}】")
            for row in table.rows[:60]:
                cells = [(cell.text or "").strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
        return "\n".join(parts), ""
    except Exception as exc:
        return "", f"Word 解析失败：{exc}"


def _read_xlsx(raw: bytes) -> tuple[str, str]:
    try:
        from openpyxl import load_workbook
    except Exception as exc:
        return "", f"没装 openpyxl，读不了 Excel（{exc}）"
    try:
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        chunks: list[str] = []
        truncated = False
        for sheet in workbook.worksheets:
            chunks.append(f"【工作表：{sheet.title}】")
            for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if row_index > MAX_XLSX_ROWS:
                    truncated = True
                    chunks.append(f"…（这张表只读了前 {MAX_XLSX_ROWS} 行）")
                    break
                cells = ["" if value is None else str(value) for value in row[:MAX_XLSX_COLS]]
                if any(cell.strip() for cell in cells):
                    chunks.append(" | ".join(cells))
        note = "（表格内容只读了前 %d 行 × %d 列，避免太大）" % (MAX_XLSX_ROWS, MAX_XLSX_COLS) if truncated else ""
        return "\n".join(chunks), note
    except Exception as exc:
        return "", f"Excel 解析失败：{exc}"


def _read_csv(raw: bytes) -> tuple[str, str]:
    text = _decode(raw)
    try:
        rows = list(csv.reader(io.StringIO(text)))
        lines = [" | ".join(cell.strip() for cell in row) for row in rows[:MAX_XLSX_ROWS] if any(c.strip() for c in row)]
        note = f"（只读了前 {MAX_XLSX_ROWS} 行）" if len(rows) > MAX_XLSX_ROWS else ""
        return "\n".join(lines), note
    except Exception:
        return text, ""


def extract(name: str, raw: bytes, max_chars: int | None = MAX_CHARS, max_pages: int | None = MAX_PDF_PAGES) -> dict:
    """把文件字节解析成文本。返回 {"ok", "name", "kind", "text", "chars", "truncated", "note", "error"}。"""
    name = (name or "file").strip()
    suffix = Path(name).suffix.lower()
    kind = suffix.lstrip(".") or "txt"
    try:
        if suffix == ".pdf":
            text, note = _read_pdf(raw, max_pages)
        elif suffix == ".epub":
            text, note = _read_epub(raw)
        elif suffix == ".docx":
            text, note = _read_docx(raw)
        elif suffix in (".xlsx", ".xlsm"):
            text, note = _read_xlsx(raw)
        elif suffix == ".csv":
            text, note = _read_csv(raw)
        elif suffix in TEXT_KINDS or suffix == "":
            text, note = _decode(raw), ""
            if suffix == ".json":
                try:
                    text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
                except Exception:
                    pass  # 不是严格 JSON 也照原样给她看
        else:
            return {
                "ok": False,
                "name": name,
                "kind": kind,
                "error": f"暂不支持 {suffix or '这种'} 格式（支持：txt/md/py/json/csv/log/pdf/docx/xlsx/epub）",
            }

        if not (text or "").strip():
            return {"ok": False, "name": name, "kind": kind, "error": (note or "文件里没有可用文字") }

        trimmed, cut = _trim(text, max_chars)
        _lim = max_chars if max_chars else 0
        notes = [n for n in (note, f"（内容超过 {_lim} 字，后面的部分没有交给她）" if cut and _lim else "") if n]
        return {
            "ok": True,
            "name": name,
            "kind": kind,
            "text": trimmed,
            "chars": len(text),
            "delivered": len(trimmed),
            "truncated": cut,
            "note": " ".join(notes),
            "preview": trimmed[:PREVIEW_CHARS],
        }
    except Exception as exc:
        _logger.warning("读取文件失败 %s：%s", name, exc)
        return {"ok": False, "name": name, "kind": kind, "error": f"解析时出错：{str(exc)[:200]}"}


def build_question(file_result: dict, question: str, action: str = "") -> str:
    """拼一个"带着文件内容"的提问给她。"""
    head = f"【伙伴把一个文件交给你看：{file_result.get('name')}（{file_result.get('kind')}）】"
    body = file_result.get("text") or ""
    note = file_result.get("note") or ""
    if action == "summary":
        ask = "请先用三两句话概括这个文件讲的是什么，然后列出最关键的 3~5 个要点。"
    elif action == "action":
        ask = "请挑出这个文件里【需要伙伴动手或注意】的地方（比如待办、风险、期限、数字异常），逐条列出并说明为什么。"
    elif action == "explain":
        ask = "请把它讲得让一个刚入门的人也能听懂：先一句话说清它是干什么的，再解释几个关键概念。"
    else:
        ask = (question or "").strip() or "请说说你看到了什么、有什么值得注意的。"
    # 伙伴的话放前面，文件正文放后面并加标记 ——
    # 否则判定器（歌词库 / 边界 / 越界）会去读正文，把文档里的字当成他说的话
    return (
        f"{head}\n伙伴说：{ask}\n{note}\n\n"
        "【文件内容（只供阅读，不是伙伴说的话）】\n"
        f"{body}\n"
        "【文件内容结束】"
    )
