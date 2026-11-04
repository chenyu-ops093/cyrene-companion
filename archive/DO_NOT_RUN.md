# ⚠️ 这个目录里的东西不要再跑

这里原来散在项目根目录，一共 31 个。它们有一个共同点：**跑过一次、结果已经进库里了，再跑没有意义**，其中一部分再跑还会出事。

## 分类

| 前缀 | 当时干什么 | 再跑的后果 |
| --- | --- | --- |
| `patch_*.py` | 拿字符串替换去改 `app.py` / `curiosity.py`，因为当时方便 | **危险**：目标文件已经改过了，再跑会重复插入同一段代码，页面直接坏 |
| `ingest_*.py` | 把 `lore_*.md`、`principles_*.txt` 灌进向量库 | 记忆重复，检索结果被同一段话挤满 |
| `fix_*.py` | 一次性修数据/文本 | 会覆盖掉后来的修改 |
| `recover_*.py` | 从 SQLite 的 WAL 里捞回旧对话 | 只在数据库坏了时才用得上，平时跑只会刷日志 |
| `merge_restored.py` | 合并恢复出来的数据库 | 会往 `sessions.db` 写重复消息 |
| `migrate_embeddings.py` | 换 embedding 模型后重建向量库 | 会把现有记忆重算一遍（几小时） |

## 什么时候才需要它们

只有一种情况：**要重建历史数据**（比如 `sessions.db` 丢了，只剩 `_restored.db`）。那种时候按这个顺序：

1. `recover_scan_wal.py`、`recover_messages.py`、`recover_transcript.py` —— 捞数据
2. `merge_restored.py` —— 合并
3. 跑完确认，然后把它们放回原处（回到根目录）再跑，因为它们假设自己在根目录。

## 想要它们彻底消失

它们都在 git 历史里。确认不需要之后：

```powershell
git rm -r archive/          # 从工作区删掉，历史还在
git log --all -- archive/   # 以后想找回来用这个
```

**但不要现在删**——先放一阵，确认这三周里一次都没用过再说。

---

整理时间：2026-11。规则见 `docs/仓库结构.md`。
