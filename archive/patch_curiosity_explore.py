"""curiosity 的"多次尝试 + 计数 + 门槛随量升"（幂等）。"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
FILE = BASE / "curiosity.py"


def main() -> int:
    t = FILE.read_text(encoding="utf-8")
    if "tries" in t and "reads" in t and "MIN_SCORE_TAIL" in t:
        print("   已改过，跳过")
        return 0

    # 把整个 explore() 换成"最多试 N 篇"的版本
    start = t.index("def explore(")
    end = t.index('if __name__ == "__main__":')
    new_explore = '''def explore(force: bool = False, notify=None) -> dict:
    """逛一次：最多试 MAX_TRIES_PER_RUN 篇，读到合适的就分享，然后结束。"""
    import web_read
    from simple_agent.agent import run_tool

    data = state()
    if not force and not data.get("enabled", True):
        return {"ok": False, "skipped": "disabled"}

    share_limit = int(data.get("share_limit") or DAILY_SHARE_LIMIT)
    read_limit = int(data.get("read_limit") or DAILY_READ_LIMIT)
    shared_today = int(data.get("shared") or 0)
    reads_today = int(data.get("reads") or 0)

    if not force and shared_today >= share_limit:
        return {"ok": False, "skipped": "daily_share_limit"}
    if not force and reads_today >= read_limit:
        return {"ok": False, "skipped": "daily_read_limit"}

    # 已经分享过 → 门槛提高（宁缺勿滥）
    min_score = MIN_SCORE if shared_today == 0 else MIN_SCORE_TAIL

    tried = 0
    last = {"ok": False, "skipped": "no_candidate"}
    while tried < MAX_TRIES_PER_RUN:
        if not force and reads_today >= read_limit:
            return last
        tried += 1

        topic = random.choice(TOPICS)
        search = run_tool("search_web", {"query": topic})
        results = search.get("results") if isinstance(search, dict) else None
        if not isinstance(results, list) or not results:
            last = {"ok": False, "skipped": "no_search_result", "topic": topic}
            continue

        seen = set(state().get("seen") or [])
        picked = None
        for item in results:
            url = (item.get("url") or "").strip()
            if not url or url in seen:
                continue
            if not web_read.is_allowed(url)[0]:
                continue
            if any(bad in url for bad in LOW_VALUE_DOMAINS):
                continue
            title_txt = (item.get("title") or "") + " " + (item.get("summary") or "")
            if any(w in title_txt for w in LOW_VALUE_WORDS):
                continue
            if len(item.get("summary") or "") < 25:
                continue
            picked = item
            break

        if picked is None:
            last = {"ok": False, "skipped": "no_usable_url", "topic": topic}
            continue

        url = picked["url"]
        page = run_tool("read_page", {"url": url})

        data = state()
        data["seen"] = list(set(data.get("seen") or []) | {url})
        data["reads"] = int(data.get("reads") or 0) + 1
        _save(STATE_FILE, data)
        reads_today = int(data.get("reads") or 0)

        if not page.get("ok"):
            last = {"ok": False, "skipped": f"read_failed:{page.get('error')}", "url": url}
            continue

        title = page.get("title") or picked.get("title") or url
        text = page.get("text") or ""
        score, why = _judge(title, text)

        if score < min_score:
            last = {
                "ok": False,
                "skipped": f"not_worth_it(score={score}, 门槛{min_score}, {why})",
                "title": title,
                "url": url,
            }
            continue

        message = _compose(title, text)

        try:
            import chromadb
            from zh_embedding import ZhEmbeddingFunction

            client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
            col = client.get_or_create_collection(
                "xilian_reading", embedding_function=ZhEmbeddingFunction()
            )
            note_id = f"reading_self_{int(time.time())}"
            doc = (
                f"【她自己读到的】{message}\\n标题：{title[:60]}｜来源：{page.get('host', '')}"
                f"｜{date.today().isoformat()}"
            )
            col.add(
                ids=[note_id],
                documents=[doc],
                metadatas=[{"source": url[:200], "title": title[:120], "self": 1}],
            )
        except Exception:
            pass

        item = {
            "id": f"c{int(time.time())}",
            "title": title[:120],
            "url": url,
            "host": page.get("host", ""),
            "message": message,
            "score": score,
            "why": why,
            "topic": topic,
            "at": time.strftime("%Y-%m-%d %H:%M"),
            "read": False,
        }
        all_items = items()
        all_items.append(item)
        _save(ITEMS_FILE, all_items[-80:])

        data = state()
        data["shared"] = int(data.get("shared") or 0) + 1
        _save(STATE_FILE, data)

        if notify:
            try:
                notify(f"人家今天读到一篇《{title[:20]}》，你看看？")
            except Exception:
                pass

        return {"ok": True, "item": item, "topic": topic, "tries": tried}

    return last


'''
    t = t[:start] + new_explore + t[end:]
    FILE.write_text(t, encoding="utf-8")
    print("   已替换 explore()（多次尝试 + 计数 + 门槛随量升）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
