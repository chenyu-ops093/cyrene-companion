# P2-A · 事实历史（当前值 / 历史版本 / 恢复）

> 目标：默认只用**当前值**；问"之前/以前/原来"时才能看到旧版本，并且旧版本必须标成"已失效"。
> 不改现有 `facts` 表结构（只加新表 `fact_history`）；旧库启动时自动回填快照，可回滚。

## 数据

新表 `fact_history`（SQLite 与 MySQL 的 DDL 同步加在 `session_store.py`）：

| 列 | 含义 |
|---|---|
| `owner` / `key` | 属于谁、哪条事实（key 不带 owner 前缀，隔离靠 owner 列） |
| `value` | 这一版的值 |
| `origin` | user / dream / invented / inferred（随版本记录） |
| `source_turn` | 哪一轮写进来的 |
| `valid_from` / `valid_to` | 生效/失效时间；`valid_to IS NULL` = 当前版本 |
| `relation` | created / updated / corrected / merged / origin_changed / deleted / restored / snapshot |
| `superseded_by` | 被哪个新值取代 |

## 写入规则

- `upsert_fact()`：值变了 → 关掉当前历史行（写 `valid_to`、`superseded_by`），插入新行；
  值没变但来源变了 → 记 `origin_changed`；新键 → `created`。
- `facts_apply.apply()` 在纠正/合并路径传 `relation="corrected"` / `"merged"`。
- `delete_fact()`：删当前值之前先把历史行关上（`relation="deleted"`），旧值仍留在历史里。
- 兼容老库：`SessionStore.init_schema()` 末尾 `_backfill_fact_history()`，
  给每个当前事实补一条 `snapshot`（`valid_from` 用原 `updated_at`），幂等。

## 读取规则

- 默认召回（提示词 facts 块）只用 `facts` 表的当前值，不看历史；
- `context_builder` 只在用户问句里出现"之前/以前/原来/先前/上次/最初/改过/变过"时，
  才加 `<partner_fact_history>` 块：挑与问句相关（或最近）的已失效行，标注
  纠正/更新/合并/恢复/已删除、起止日期和来源，并明确写"以前的说法（已失效）"；
- `list_fact_history(owner, key=None, limit=40, include_current=True)`
  与 `restore_fact(owner, key, history_id=None)` 提供查询与回滚。

## 测试

- `tests/test_p2a_fact_history.py`（8 条）：
  - 创建/纠正 → 当前值 + 旧版本（valid_to / superseded_by / relation）
  - 仅来源变化（dream→user）→ origin_changed，旧版保留
  - 删除 → 当前无此键，历史仍有旧值且 relation=deleted
  - 恢复 → 当前值回到旧版本，新增 restored 版本
  - 其他 owner 看不到历史
  - facts_apply 纠正写入关系
  - 老库（无 fact_history 表）启动回填 snapshot，再更新可正常关旧开新
  - 提示词：当前问句不含旧值；问"之前"时才出现旧值与"以前的说法"
- P2-E 的 `stale` 项也增加了"问之前才召回旧值"的检查（7/7）。

## 限制

- 回填只补当前值的一条快照，无法还原历史迁移前的更早版本；
- 历史不会自动清理（后续可按 owner/天数归档，本阶段未做）；
- "之前"目前是问句关键词触发，不是语义理解；问法太绕可能漏；
- 不合并同主题的多个值——每条版本独立保留（符合"不要把所有同主题事实合并成一个值"）。
