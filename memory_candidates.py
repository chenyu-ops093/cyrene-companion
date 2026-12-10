"""记忆候选：模型提的东西先进"待审"，审核通过才进向量库。

为什么不能直接写
    他说「最近偶尔会听钢琴曲」，模型很容易写成「伙伴喜欢听钢琴曲（确定）」。
    一次推测进库，之后每轮都会被检索出来当成事实——污染是不可逆的。
    所以：候选 → pending → 人（或规则）确认 → 才 active。

状态
    pending   等你审
    approved  已进向量库
    rejected  丢掉

用法
    add(owner, [{"content":…, "category":…, "source":…, "confidence":…, "importance":…}])
    pending_list(owner) -> list[dict]
    approve(cid)   -> 写进 chroma（metadata 里带 source/confidence/importance）
    reject(cid)
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

PENDING_TTL_DAYS = 7

import config

DB = Path(config.SESSION_DB)

# 允许的来源（模型自己说"确定"不算数，得是这几类之一）
SOURCES = {
    "user_explicit": 1.0,        # 他明确说过
    "user_inferred": 0.5,        # 模型推测的（默认不能直接 active）
    "shared_experience": 1.0,    # 双方一起经历的
    "character_lore": 1.0,       # 角色设定
    "character_experience": 0.9,  # 她自己的经历
    "external_source": 0.8,      # 外部资料
}

CATEGORIES = {
    "partner_fact", "partner_preference", "shared_event",
    "character_fact", "character_preference", "other",
}


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(str(DB), timeout=5)
    con.execute(
        """CREATE TABLE IF NOT EXISTS memory_candidates (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               owner TEXT NOT NULL,
               content TEXT NOT NULL,
               category TEXT,
               source TEXT,
               confidence REAL,
               importance INTEGER,
               status TEXT NOT NULL DEFAULT 'pending',
               created_at TEXT NOT NULL,
               decided_at TEXT,
               note TEXT,
               expires_at TEXT
           )"""
    )
    cols = {r[1] for r in con.execute("PRAGMA table_info(memory_candidates)")}
    if "expires_at" not in cols:
        con.execute("ALTER TABLE memory_candidates ADD COLUMN expires_at TEXT")
    con.commit()
    return con


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def add(owner: str, items: list[dict]) -> int:
    """收下一批候选（自动夹紧来源/置信度/类别）。返回新增条数。"""
    owner = str(owner or "local")
    n = 0
    con = _conn()
    try:
        for it in items or []:
            if not isinstance(it, dict):
                continue
            content = str(it.get("content") or "").strip()
            if not content:
                continue
            source = str(it.get("source") or "user_inferred")
            if source not in SOURCES:
                source = "user_inferred"
            category = str(it.get("category") or "other")
            if category not in CATEGORIES:
                category = "other"
            try:
                conf = float(it.get("confidence", SOURCES[source]))
            except Exception:
                conf = SOURCES[source]
            conf = max(0.0, min(1.0, conf))
            # 推测来源的置信度不许写到 1.0（最多 0.6）
            if source == "user_inferred":
                conf = min(conf, 0.6)
            try:
                imp = int(it.get("importance", 3))
            except Exception:
                imp = 3
            imp = max(1, min(5, imp))

            # 同 owner 同内容只留一条
            dup = con.execute(
                "SELECT id FROM memory_candidates WHERE owner=? AND content=? AND status='pending'",
                (owner, content),
            ).fetchone()
            if dup:
                continue
            con.execute(
                "INSERT INTO memory_candidates(owner, content, category, source, confidence, "
                "importance, status, created_at, expires_at) "
                "VALUES(?,?,?,?,?,?, 'pending', ?, ?)",
                (owner, content[:300], category, source, conf, imp, _now(),
                 (__import__("datetime").datetime.now() + __import__("datetime").timedelta(days=PENDING_TTL_DAYS)).strftime("%Y-%m-%d %H:%M")),
            )
            n += 1
        con.commit()
        return n
    finally:
        con.close()


def pending_list(owner: str, limit: int = 50) -> list[dict]:
    con = _conn()
    try:
        rows = con.execute(
            "SELECT id, content, category, source, confidence, importance, created_at "
            "FROM memory_candidates WHERE owner=? AND status='pending' ORDER BY id DESC LIMIT ?",
            (str(owner or "local"), limit),
        ).fetchall()
        return [
            {"id": r[0], "content": r[1], "category": r[2], "source": r[3],
             "confidence": r[4], "importance": r[5], "created_at": r[6]}
            for r in rows
        ]
    finally:
        con.close()


def approve(cid: int) -> bool:
    """审核通过：写进向量库，metadata 带上来源/可信度/重要度。"""
    con = _conn()
    try:
        row = con.execute(
            "SELECT owner, content, category, source, confidence, importance "
            "FROM memory_candidates WHERE id=? AND status='pending'",
            (int(cid),),
        ).fetchone()
        if not row:
            return False
        owner, content, category, source, conf, imp = row
        # 推测出来的默认不允许直接 active，除非人工把来源改过
        if source == "user_inferred" and float(conf) < 0.75:
            con.execute(
                "UPDATE memory_candidates SET status='rejected', decided_at=?, "
                "note='推断来源、置信度不足，不自动入库' WHERE id=?",
                (_now(), int(cid)),
            )
            con.commit()
            return False
        ok = _write_to_chroma(owner, content, category, source, float(conf), int(imp))
        con.execute(
            "UPDATE memory_candidates SET status=?, decided_at=? WHERE id=?",
            ("approved" if ok else "pending", _now(), int(cid)),
        )
        con.commit()
        return ok
    finally:
        con.close()


def _write_to_chroma(owner: str, content: str, category: str, source: str,
                     confidence: float, importance: int) -> bool:
    try:
        from memory_rag import rag

        col = getattr(rag, "collection", None)
        if col is None:
            return False
        import hashlib

        doc_id = "cand_" + hashlib.sha256(f"{owner}|{content}".encode("utf-8")).hexdigest()[:24]
        col.upsert(
            documents=[content],
            ids=[doc_id],
            metadatas=[{
                "type": "candidate",
                "owner": owner,
                "category": category,
                "source": source,
                "confidence": float(confidence),
                "importance": int(importance),
                "status": "active",
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            }],
        )
        return True
    except Exception as exc:
        try:
            config.get_logger().warning("候选记忆入库失败：%s", exc)
        except Exception:
            pass
        return False


def reject(cid: int, note: str = "") -> bool:
    con = _conn()
    try:
        cur = con.execute(
            "UPDATE memory_candidates SET status='rejected', decided_at=?, note=? "
            "WHERE id=? AND status='pending'",
            (_now(), note, int(cid)),
        )
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()


def stats(owner: str) -> dict:
    con = _conn()
    try:
        rows = con.execute(
            "SELECT status, COUNT(*) FROM memory_candidates WHERE owner=? GROUP BY status",
            (str(owner or "local"),),
        ).fetchall()
        return {k: v for k, v in rows}
    finally:
        con.close()


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    print("   待审:", len(pending_list("local")))
    print("   统计:", stats("local"))


# ── 自动审核（不让人肉审）──────────────────────────────────────
# 规则：
#   user_explicit 且不是"今天/现在"这类当天事 → 通过
#   shared_experience 且重要度 ≥4           → 通过
#   user_inferred                            → 直接丢（推断不进长期记忆）
#   其余                                      → 留 7 天，到期自动丢
_DAY_WORDS = ("今天", "现在", "正在", "刚才", "今晚", "明天", "昨晚", "这会儿")


def auto_decide(owner: str, user_text: str = "") -> dict:
    """把 owner 下所有 pending 按规则判一遍。返回 {approved, rejected, kept}。"""
    owner = str(owner or "local")
    _cleanup_expired(owner)
    out = {"approved": 0, "rejected": 0, "kept": 0}
    con = _conn()
    try:
        rows = con.execute(
            "SELECT id, content, source, confidence, importance FROM memory_candidates "
            "WHERE owner=? AND status='pending'",
            (owner,),
        ).fetchall()
    finally:
        con.close()

    for cid, content, source, conf, imp in rows:
        src = str(source or "user_inferred")
        content_s = str(content or "")
        if src == "user_inferred":
            reject(cid, "推断来源，不自动入库")
            out["rejected"] += 1
            continue
        day_scoped = any(w in content_s for w in _DAY_WORDS)
        if src == "user_explicit" and float(conf) >= 0.9 and not day_scoped:
            ok = approve(cid)
            out["approved" if ok else "kept"] += 1
            continue
        if src == "shared_experience" and int(imp) >= 4:
            ok = approve(cid)
            out["approved" if ok else "kept"] += 1
            continue
        out["kept"] += 1
    return out


def _cleanup_expired(owner: str) -> int:
    con = _conn()
    try:
        cur = con.execute(
            "UPDATE memory_candidates SET status='rejected', decided_at=?, note='过期未处理' "
            "WHERE owner=? AND status='pending' AND expires_at IS NOT NULL AND expires_at < ?",
            (_now(), str(owner or "local"), _now()),
        )
        con.commit()
        return cur.rowcount
    finally:
        con.close()
