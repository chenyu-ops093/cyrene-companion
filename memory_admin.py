"""记忆管理的动作层：列、删一条、清空长期记忆。

为什么单独一层
    向量库的 list/delete 在 memory_rag 里，但「清空」要先备份、再分页删，
    还要带上 facts。UI 不该直接拼这些步骤。

边界
    - 只动「长期记忆」：向量库里的对话记忆 + 关于你的事实。
    - 不动对话记录、日记、收藏、纪念日、关系状态。
    - 清空前一定写一份 JSON 备份到 backups/。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import config

BASE = Path(config.BASE_DIR)
BACKUP_DIR = BASE / "backups"


def list_memories(owner: str = "local", limit: int = 10, offset: int = 0) -> list[dict]:
    try:
        from memory_rag import rag

        return rag.list_owned(owner or "local", limit=limit, offset=offset)
    except Exception as exc:
        config.get_logger().warning("列出记忆失败：%s", exc)
        return []


def delete_memory(memory_id: str, owner: str = "local") -> bool:
    try:
        from memory_rag import rag

        return bool(rag.delete_memory(str(memory_id or ""), owner=owner or "local"))
    except Exception as exc:
        config.get_logger().warning("删除记忆失败：%s", exc)
        return False


def _facts(owner: str) -> list[dict]:
    try:
        from session_store import store

        return list(store.list_facts(owner or "local", limit=2000) or [])
    except Exception:
        return []


def _write_backup(owner: str, memories: list[dict], facts: list[dict]) -> str:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = BACKUP_DIR / f"memory_wipe_{owner}_{stamp}.json"
    payload = {
        "owner": owner,
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "memories": memories,
        "facts": facts,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def wipe(owner: str = "local", include_facts: bool = True) -> dict:
    """清空这个人的长期记忆；先备份，再删。返回删了多少、备份在哪。"""
    owner = owner or "local"
    memories: list[dict] = []
    offset = 0
    while True:
        batch = list_memories(owner, limit=200, offset=offset)
        if not batch:
            break
        memories.extend(batch)
        offset += len(batch)
        if offset > 20000:
            break

    facts = _facts(owner) if include_facts else []
    backup = _write_backup(owner, memories, facts)

    deleted_mem = 0
    for item in memories:
        if delete_memory(str(item.get("id") or ""), owner):
            deleted_mem += 1

    deleted_fact = 0
    if include_facts:
        try:
            from session_store import store

            for f in facts:
                key = str(f.get("key") or "")
                if key and store.delete_fact(owner, key):
                    deleted_fact += 1
        except Exception as exc:
            config.get_logger().warning("清空事实失败：%s", exc)

    # 待审候选也清掉：不然下次一审核，清掉的记忆又回来了
    dropped_candidates = 0
    try:
        import memory_candidates as mc

        for c in mc.pending_list(owner, limit=500) or []:
            if mc.reject(int(c.get("id") or 0), "wipe"):
                dropped_candidates += 1
    except Exception:
        pass

    return {
        "memories": deleted_mem,
        "facts": deleted_fact,
        "candidates": dropped_candidates,
        "scanned": len(memories),
        "backup": backup,
    }
