"""会话与消息的持久化存储 —— 多窗口/多会话的地基。

支持两种后端（自动选择）：
- **SQLite**（默认，桌面版/本地）：单文件数据库，WAL + busy_timeout 抗并发写。
- **MySQL**（云端持久化）：只要环境变量里有 MYSQL_ADDRESS 就会自动用它，
  这样云托管实例被回收/重新部署后，会话记录依然在。
  连不上/没装驱动会自动退回 SQLite，**绝不会因此崩掉**。

为什么需要它
- 旧版把对话存成单个 chat_history.json：Streamlit 里每个浏览器标签页是独立 session，
  两个窗口同时聊天就会互相覆盖；中间记忆的水位线用的是「全局列表下标」，多会话必然串台。
- 这里用一张库解决：会话列表、消息、阶段性总结全部按 session_id 隔离，
  水位线改用消息主键（covered_message_id）。

兼容与降级
- 旧的 chat_history.json / summaries_v2.json 只做一次性导入，**原文件保持不动**。
- 数据库打不开时自动退化成内存库，页面照常可用（只是不落盘）。
- 云端（IS_CLOUD）用临时库 + 每个浏览器会话各自一个 session，不把聊天记录写到服务器用户目录。
- 表结构里预留了 owner 字段，多用户隔离靠它。
"""

from __future__ import annotations

import datetime
import importlib.util
import os
import re
import sqlite3
import tempfile
import threading
import time
import uuid
from pathlib import Path

import config
from text_utils import strip_thinking

DEFAULT_TITLE = "新的会话"
MAIN_TITLE = "昔涟的专属频道"

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL DEFAULT '',
    owner       TEXT NOT NULL DEFAULT 'local',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    archived    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    turn_id     TEXT,
    client_id   TEXT,
    image_url   TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
CREATE TABLE IF NOT EXISTS summaries (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id          TEXT NOT NULL,
    text                TEXT NOT NULL,
    turn_id             TEXT,
    covered_message_id  INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_summaries_session ON summaries(session_id, id);
CREATE TABLE IF NOT EXISTS facts (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    owner       TEXT NOT NULL DEFAULT 'local',
    updated_at  TEXT NOT NULL,
    source_turn TEXT,
    status          TEXT NOT NULL DEFAULT 'open',
    mentions        INTEGER DEFAULT 0,
    last_mentioned  TEXT,
    origin          TEXT
);
CREATE TABLE IF NOT EXISTS fact_history (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    owner         TEXT NOT NULL,
    key           TEXT NOT NULL,
    value         TEXT NOT NULL,
    origin        TEXT,
    source_turn   TEXT,
    valid_from    TEXT NOT NULL,
    valid_to      TEXT,
    relation      TEXT,
    superseded_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_fact_history_owner_key ON fact_history(owner, key, id);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS moods (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL,
    day        TEXT NOT NULL,
    mood       TEXT NOT NULL,
    note       TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(owner, day)
);
CREATE TABLE IF NOT EXISTS milestones (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL,
    title      TEXT NOT NULL,
    day        TEXT NOT NULL,
    repeat     TEXT NOT NULL DEFAULT 'none',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS diary (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL,
    day        TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'daily',
    title      TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(owner, day, kind)
);
CREATE TABLE IF NOT EXISTS favorites (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'thing',
    content    TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""

# MySQL 版表结构：主键列必须限长（TEXT 不能做主键）、自增写法不同、索引写在建表里
SCHEMA_MYSQL = """
CREATE TABLE IF NOT EXISTS favorites (
    id          BIGINT       NOT NULL AUTO_INCREMENT,
    owner       VARCHAR(128) NOT NULL DEFAULT 'local',
    kind        VARCHAR(32)  NOT NULL DEFAULT 'thing',
    content     VARCHAR(255) NOT NULL,
    note        TEXT         NULL,
    source      VARCHAR(64)  NULL,
    created_at  VARCHAR(32)  NOT NULL,
    PRIMARY KEY (id),
    KEY idx_favorites_owner (owner, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS sessions (
    id          VARCHAR(64)  NOT NULL,
    title       VARCHAR(255) NOT NULL DEFAULT '',
    owner       VARCHAR(128) NOT NULL DEFAULT 'local',
    created_at  VARCHAR(32)  NOT NULL,
    updated_at  VARCHAR(32)  NOT NULL,
    archived    INT          NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    KEY idx_sessions_owner (owner, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS messages (
    id          BIGINT       NOT NULL AUTO_INCREMENT,
    session_id  VARCHAR(64)  NOT NULL,
    role        VARCHAR(16)  NOT NULL,
    content     LONGTEXT     NOT NULL,
    turn_id     VARCHAR(64)  NULL,
    client_id   VARCHAR(64)  NULL,
    image_url   VARCHAR(255) NULL,
    created_at  VARCHAR(32)  NOT NULL,
    PRIMARY KEY (id),
    KEY idx_messages_session (session_id, id),
    KEY idx_messages_client (session_id, client_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS summaries (
    id                  BIGINT      NOT NULL AUTO_INCREMENT,
    session_id          VARCHAR(64) NOT NULL,
    text                LONGTEXT    NOT NULL,
    turn_id             VARCHAR(64) NULL,
    covered_message_id  BIGINT      NOT NULL DEFAULT 0,
    created_at          VARCHAR(32) NOT NULL,
    PRIMARY KEY (id),
    KEY idx_summaries_session (session_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS facts (
    `key`       VARCHAR(191) NOT NULL,
    value       LONGTEXT     NOT NULL,
    owner       VARCHAR(128) NOT NULL DEFAULT 'local',
    updated_at  VARCHAR(32)  NOT NULL,
    source_turn VARCHAR(64)  NULL,
    `origin`     VARCHAR(32)  NULL,
    PRIMARY KEY (`key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS fact_history (
    id            BIGINT       NOT NULL AUTO_INCREMENT,
    owner         VARCHAR(128) NOT NULL,
    `key`         VARCHAR(191) NOT NULL,
    value         LONGTEXT     NOT NULL,
    `origin`      VARCHAR(32)  NULL,
    source_turn   VARCHAR(64)  NULL,
    valid_from    VARCHAR(32)  NOT NULL,
    valid_to      VARCHAR(32)  NULL,
    relation      VARCHAR(32)  NULL,
    superseded_by LONGTEXT     NULL,
    PRIMARY KEY (id),
    KEY idx_fact_history_owner_key (owner, `key`, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS meta (
    `key`   VARCHAR(191) NOT NULL,
    value   LONGTEXT     NOT NULL,
    PRIMARY KEY (`key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS moods (
    id         BIGINT       NOT NULL AUTO_INCREMENT,
    owner      VARCHAR(128) NOT NULL,
    day        VARCHAR(16)  NOT NULL,
    mood       VARCHAR(32)  NOT NULL,
    note       VARCHAR(500) NULL,
    created_at VARCHAR(32)  NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uniq_moods_owner_day (owner, day)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS milestones (
    id         BIGINT       NOT NULL AUTO_INCREMENT,
    owner      VARCHAR(128) NOT NULL,
    title      VARCHAR(255) NOT NULL,
    day        VARCHAR(16)  NOT NULL,
    repeat     VARCHAR(16)  NOT NULL DEFAULT 'none',
    created_at VARCHAR(32)  NOT NULL,
    PRIMARY KEY (id),
    KEY idx_milestones_owner (owner, day)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS diary (
    id         BIGINT       NOT NULL AUTO_INCREMENT,
    owner      VARCHAR(128) NOT NULL,
    day        VARCHAR(16)  NOT NULL,
    kind       VARCHAR(16)  NOT NULL DEFAULT 'daily',
    title      VARCHAR(255) NOT NULL DEFAULT '',
    body       LONGTEXT     NOT NULL,
    created_at VARCHAR(32)  NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uniq_diary_owner_day_kind (owner, day, kind),
    KEY idx_diary_owner (owner, day)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

# 少数几条语句在两种数据库里写法不同：按整句替换，最清晰也最安全
_MYSQL_STATEMENTS = [
    (
        "SELECT value FROM meta WHERE key = ?",
        "SELECT `value` FROM meta WHERE `key` = %s",
    ),
    (
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        "INSERT INTO meta(`key`, `value`) VALUES(%s, %s) "
        "ON DUPLICATE KEY UPDATE `value` = VALUES(`value`)",
    ),
    (
        "ORDER BY s.updated_at DESC, s.rowid DESC",
        "ORDER BY s.updated_at DESC, s.created_at DESC",
    ),
]


def mysql_settings() -> dict | None:
    """从环境变量读 MySQL 配置；没配置或没装驱动就返回 None（表示别用 MySQL）。"""
    address = (os.getenv("MYSQL_ADDRESS") or "").strip()
    if not address:
        return None
    if importlib.util.find_spec("pymysql") is None:
        config.get_logger().warning("检测到 MYSQL_ADDRESS 但没装 pymysql，改用 SQLite")
        return None

    host, _, port_text = address.partition(":")
    try:
        port = int((port_text or "3306").strip() or 3306)
    except ValueError:
        port = 3306
    return {
        "host": host.strip() or "127.0.0.1",
        "port": port,
        "user": (os.getenv("MYSQL_USERNAME") or "root").strip(),
        "password": os.getenv("MYSQL_PASSWORD") or "",
        "database": (os.getenv("MYSQL_DATABASE") or "xilian").strip() or "xilian",
    }


class _SqliteBackend:
    """SQLite 后端（桌面版默认）。打开失败会自动退化成内存库。"""

    dialect = "sqlite"

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.mode = "sqlite"
        self.error: str | None = None
        self._lock = threading.RLock()
        self.conn = self._connect(self.path)

    def _connect(self, path: Path) -> sqlite3.Connection:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")      # 多窗口并发写入靠它
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=5000")     # 写锁冲突时等 5 秒而不是直接报错
            return conn
        except Exception as exc:
            self.error = str(exc)
            config.get_logger().warning("会话库打开失败，改用内存库（本轮不落盘）：%s", exc)
            self.mode = "memory"
            self.path = Path(":memory:")
            conn = sqlite3.connect(":memory:", check_same_thread=False)
            conn.row_factory = sqlite3.Row
            return conn

    def translate(self, sql: str) -> str:
        return sql

    def query(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            cur = self.conn.execute(sql, params)
            rows = cur.fetchall()
            cur.close()
            return [dict(row) for row in rows]

    def execute(self, sql: str, params=()) -> int:
        with self._lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            rowid = cur.lastrowid
            cur.close()
            return int(rowid) if rowid is not None else 0

    def init_schema(self) -> bool:
        with self._lock:
            self.conn.executescript(SCHEMA)
            # 老库补列（facts 的 status / mentions / last_mentioned）
            try:
                cols = {r[1] for r in self.conn.execute("PRAGMA table_info(facts)")}
                for name, ddl in (
                    ("status", "TEXT NOT NULL DEFAULT 'open'"),
                    ("mentions", "INTEGER DEFAULT 0"),
                    ("last_mentioned", "TEXT"),
                    ("origin", "TEXT"),
                ):
                    if name not in cols:
                        self.conn.execute(f"ALTER TABLE facts ADD COLUMN {name} {ddl}")
            except Exception:
                pass
            self.conn.commit()
        return True

    def migrate(self) -> None:
        """老库补列（新建表已包含这些列，这里是给"已存在的旧库"用）。"""
        try:
            columns = {row["name"] for row in self.query("PRAGMA table_info(messages)")}
            if "client_id" not in columns:
                self.execute("ALTER TABLE messages ADD COLUMN client_id TEXT")
                config.get_logger().info("已为旧库补上 messages.client_id 列")
            if "image_url" not in columns:
                self.execute("ALTER TABLE messages ADD COLUMN image_url TEXT")
                config.get_logger().info("已为旧库补上 messages.image_url 列")
        except Exception as exc:
            config.get_logger().warning("补列失败（不影响使用）：%s", exc)

    def describe(self) -> str:
        return str(self.path)

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass


class _MysqlBackend:
    """MySQL 后端（云端持久化）。连不上会抛异常，由上层回退 SQLite。"""

    dialect = "mysql"
    mode = "mysql"

    def __init__(self, settings: dict) -> None:
        import pymysql  # 只有真的用 MySQL 时才需要装

        self.pymysql = pymysql
        self.settings = settings
        self.database = settings["database"]
        self.error: str | None = None
        self._local = threading.local()

        # 先连一次（不指定库）并确保库存在
        root = pymysql.connect(
            host=settings["host"],
            port=settings["port"],
            user=settings["user"],
            password=settings["password"],
            charset="utf8mb4",
            autocommit=True,
            connect_timeout=8,
        )
        try:
            with root.cursor() as cur:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{self.database}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
        finally:
            root.close()

    # ---------------- 连接（线程各一份，断线自动重连） ----------------
    def _new_conn(self):
        s = self.settings
        return self.pymysql.connect(
            host=s["host"],
            port=s["port"],
            user=s["user"],
            password=s["password"],
            database=self.database,
            charset="utf8mb4",
            autocommit=True,
            connect_timeout=8,
            read_timeout=60,
            write_timeout=60,
            cursorclass=self.pymysql.cursors.DictCursor,
        )

    def _conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.ping(reconnect=True)
                return conn
            except Exception:
                pass
        conn = self._new_conn()
        self._local.conn = conn
        return conn

    # ---------------- SQL 方言转换 ----------------
    def translate(self, sql: str) -> str:
        for sqlite_sql, mysql_sql in _MYSQL_STATEMENTS:
            if sqlite_sql in sql:
                sql = sql.replace(sqlite_sql, mysql_sql)
        return sql.replace("?", "%s")

    def query(self, sql: str, params=()) -> list[dict]:
        conn = self._conn()
        with conn.cursor() as cur:
            cur.execute(self.translate(sql), params or ())
            return [dict(row) for row in cur.fetchall()]

    def execute(self, sql: str, params=()) -> int:
        conn = self._conn()
        with conn.cursor() as cur:
            cur.execute(self.translate(sql), params or ())
            conn.commit()
            return int(cur.lastrowid or 0)

    def init_schema(self) -> bool:
        conn = self._conn()
        for statement in [s.strip() for s in SCHEMA_MYSQL.split(";") if s.strip()]:
            with conn.cursor() as cur:
                cur.execute(statement)
        conn.commit()
        return True

    def migrate(self) -> None:
        """老库补列：已存在的 messages 表加 client_id / image_url（幂等）。"""
        conn = self._conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SHOW COLUMNS FROM messages LIKE 'client_id'")
                if not cur.fetchall():
                    cur.execute("ALTER TABLE messages ADD COLUMN client_id VARCHAR(64) NULL")
                    cur.execute(
                        "ALTER TABLE messages ADD KEY idx_messages_client (session_id, client_id)"
                    )
                    config.get_logger().info("已为 MySQL 旧表补上 client_id 列")
                cur.execute("SHOW COLUMNS FROM messages LIKE 'image_url'")
                if not cur.fetchall():
                    cur.execute("ALTER TABLE messages ADD COLUMN image_url VARCHAR(255) NULL")
                    config.get_logger().info("已为 MySQL 旧表补上 image_url 列")
            conn.commit()
        except Exception as exc:
            config.get_logger().warning("MySQL 补列失败（不影响使用）：%s", exc)

    def describe(self) -> str:
        s = self.settings
        return f"mysql://{s['user']}@{s['host']}:{s['port']}/{self.database}"

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def default_db_path() -> Path:
    """云端用临时库（不留痕），本地用项目根目录下的 sessions.db。"""
    if config.IS_CLOUD:
        return Path(tempfile.gettempdir()) / f"xilian_sessions_{os.getpid()}.db"
    return config.SESSION_DB


def build_backend(db_path=None):
    """挑后端：显式给了路径（测试用）→ SQLite；否则配了 MySQL 就优先 MySQL。"""
    if db_path is not None:
        return _SqliteBackend(Path(db_path))

    settings = mysql_settings()
    if settings:
        try:
            backend = _MysqlBackend(settings)
            config.get_logger().info("会话存储：MySQL（%s）", backend.describe())
            return backend
        except Exception as exc:
            config.get_logger().warning("MySQL 连接失败，本次改用 SQLite：%s", exc)
    backend = _SqliteBackend(default_db_path())
    config.get_logger().info("会话存储：SQLite（%s）", backend.describe())
    return backend


class SessionStore:
    def __init__(self, db_path=None, owner: str = "local") -> None:
        self.owner = owner
        self._lock = threading.RLock()
        # 后端自动选择：显式路径 → SQLite；配了 MYSQL_ADDRESS → MySQL（失败自动回退）
        self.backend = build_backend(db_path)
        self.mode = getattr(self.backend, "mode", self.backend.dialect)
        self.error = getattr(self.backend, "error", None)
        self.path = self.backend.describe()
        # 建表放在构造函数里：无论谁 new 一个 SessionStore 都立刻可用（重复调用是幂等的）
        self.init_schema()

    # ---------------- 建表 ----------------
    def init_schema(self) -> bool:
        try:
            ok = bool(self.backend.init_schema())
            migrate = getattr(self.backend, "migrate", None)
            if migrate is not None:
                migrate()   # 旧库补列（幂等，失败也不影响使用）
            try:
                self._backfill_fact_history()   # P2-A：老库当前事实补一条历史快照
            except Exception as _exc_fh:
                config.get_logger().warning("事实历史回填失败（忽略）：%s", _exc_fh)
            return ok
        except Exception as exc:
            self.error = str(exc)
            config.get_logger().warning("建表失败：%s", exc)
            return False

    @property
    def conn(self):
        """兼容旧代码：SQLite/内存后端才有连接对象；MySQL 后端返回 None。

        （自检里用它判断"数据库不可用时是否退化成内存库且仍可用"。）
        """
        return getattr(self.backend, "conn", None)

    # ---------------- 低层工具 ----------------
    def _rows(self, sql: str, params=()) -> list[dict]:
        try:
            return self.backend.query(sql, params)
        except Exception as exc:
            config.get_logger().warning("查询失败：%s | %s", exc, sql.split("\n")[0][:80])
            return []

    def _write(self, sql: str, params=()) -> int | None:
        try:
            return self.backend.execute(sql, params)
        except Exception as exc:
            config.get_logger().warning("写入失败：%s", exc)
            return None

    # ---------------- meta ----------------
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        rows = self._rows("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else default

    def set_meta(self, key: str, value: str) -> bool:
        return self._write(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        ) is not None

    # ---------------- 情绪花圃（每天一朵花） ----------------
    def set_mood(self, owner: str, day: str, mood: str, note: str | None = None) -> bool:
        """种下/改掉某一天的心情花（同一人同一天只有一朵）。"""
        owner = owner or "local"
        if not day or not mood:
            return False
        # REPLACE INTO 在 SQLite 和 MySQL 里都支持；配合 UNIQUE(owner, day) 实现"覆盖"
        return (
            self._write(
                "REPLACE INTO moods(owner, day, mood, note, created_at) VALUES(?, ?, ?, ?, ?)",
                (owner, day, mood, (note or "")[:500] or None, _now()),
            )
            is not None
        )

    def get_mood(self, owner: str, day: str) -> dict | None:
        rows = self._rows(
            "SELECT owner, day, mood, note, created_at FROM moods WHERE owner = ? AND day = ?",
            (owner or "local", day),
        )
        return dict(rows[0]) if rows else None

    def list_moods(self, owner: str, days: int = 30) -> list[dict]:
        """最近 N 天的心情花（按日期倒序）。"""
        rows = self._rows(
            "SELECT day, mood, note, created_at FROM moods WHERE owner = ? "
            "ORDER BY day DESC LIMIT ?",
            (owner or "local", max(1, int(days))),
        )
        return [dict(r) for r in rows]

    def count_moods(self, owner: str, days: int = 7) -> dict:
        """最近 N 天各心情的天数（给"她记得你最近心情"用）。

        每天只有一朵花，所以直接取最近 N 条再统计，避免 GROUP BY 的方言差异。
        """
        rows = self._rows(
            "SELECT mood FROM moods WHERE owner = ? ORDER BY day DESC LIMIT ?",
            (owner or "local", max(1, int(days))),
        )
        counts: dict[str, int] = {}
        for row in rows:
            key = str(row["mood"])
            counts[key] = counts.get(key, 0) + 1
        return counts

    # ---------------- 纪念日 ----------------
    def add_milestone(self, owner: str, title: str, day: str, repeat: str = "none") -> int:
        owner = owner or "local"
        title = (title or "").strip()[:255]
        if not title or not day:
            return 0
        repeat = repeat if repeat in ("none", "monthly", "yearly") else "none"
        rowid = self._write(
            "INSERT INTO milestones(owner, title, day, repeat, created_at) VALUES(?, ?, ?, ?, ?)",
            (owner, title, day, repeat, _now()),
        )
        return int(rowid or 0)

    def list_milestones(self, owner: str) -> list[dict]:
        rows = self._rows(
            "SELECT id, title, day, repeat, created_at FROM milestones WHERE owner = ? "
            "ORDER BY day DESC",
            (owner or "local",),
        )
        return [dict(r) for r in rows]

    def delete_milestone(self, milestone_id: int, owner: str) -> bool:
        return (
            self._write(
                "DELETE FROM milestones WHERE id = ? AND owner = ?",
                (int(milestone_id), owner or "local"),
            )
            is not None
        )

    def count_active_days(self, owner: str) -> int:
        """他有说话的不同日期数（"一起待过多少天"）。"""
        rows = self._rows(
            "SELECT DISTINCT substr(created_at, 1, 10) AS d FROM messages "
            "WHERE role = 'user' AND d IS NOT NULL AND d != '' "
            "AND session_id IN (SELECT id FROM sessions WHERE owner = ?)",
            (owner or "local",),
        )
        return len([r for r in rows if r["d"]])

    def first_session_at(self, owner: str) -> str | None:
        """第一次聊天的时间（用来算"认识满月/周年"）。"""
        rows = self._rows(
            "SELECT created_at FROM sessions WHERE owner = ? ORDER BY created_at ASC LIMIT 1",
            (owner or "local",),
        )
        return str(rows[0]["created_at"]) if rows else None

    # ---------------- 「关于伙伴的事实」（她自己记下来的，不靠检索） ----------------
    # 表里 key 是主键（全局唯一），所以实际存的是 "owner::字段名"，避免不同用户互相覆盖。
    def _fact_key(self, owner: str, key: str) -> str:
        return f"{owner or 'local'}::{str(key).strip()}"

    # 当天就会过期的"状态类"字段：不写进事实表。
    # 事实表没有有效期，一旦写进去，"今日节气=立冬""晚饭=已吃过"明天还会被当成现在。
    _DAY_SCOPED_WORDS = (
        "今日", "今天", "今晚", "早饭", "午饭", "晚饭", "宵夜",
        "节气", "天气感受", "正在做", "此刻", "现在在", "刚才",
    )

    def _is_day_scoped(self, key: str) -> bool:
        k = str(key or "")
        return any(w in k for w in self._DAY_SCOPED_WORDS)

    @staticmethod
    def _now_str() -> str:
        return _now()

    def _open_history_id(self, owner: str, key: str) -> int | None:
        rows = self._rows(
            "SELECT id FROM fact_history WHERE owner = ? AND key = ? AND valid_to IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (owner or "local", str(key)),
        )
        return int(rows[0]["id"]) if rows else None

    def _close_history(self, owner: str, key: str, when: str, relation: str,
                       superseded_by: str | None) -> None:
        hid = self._open_history_id(owner, key)
        if hid is None:
            return
        self._write(
            "UPDATE fact_history SET valid_to = ?, relation = ?, "
            "superseded_by = ? WHERE id = ?",
            (when, relation, superseded_by, hid),
        )

    def _ensure_history_snapshot(self, owner: str, key: str, old_value: str,
                                 old_origin: str, old_updated: str,
                                 old_source_turn: str | None) -> None:
        """当前事实如果还没有对应的未失效历史行，先补一条快照（兼容老库）。"""
        rows = self._rows(
            "SELECT id, value, COALESCE(origin,'') AS origin FROM fact_history "
            "WHERE owner = ? AND key = ? AND valid_to IS NULL ORDER BY id DESC LIMIT 1",
            (owner or "local", str(key)),
        )
        if rows:
            return
        self._write(
            "INSERT INTO fact_history(owner, key, value, origin, source_turn, valid_from, "
            "valid_to, relation, superseded_by) VALUES(?, ?, ?, ?, ?, ?, NULL, ?, NULL)",
            (owner or "local", str(key), str(old_value), str(old_origin or ""),
             old_source_turn, old_updated or self._now_str(), "snapshot"),
        )

    def _append_fact_history(self, owner: str, key: str, value: str, origin: str,
                             source_turn: str | None, when: str, relation: str,
                             old_value: str | None = None, old_origin: str = "",
                             old_updated: str = "", old_source_turn: str | None = None) -> None:
        if old_value is not None:
            # 先保证旧版本有一条未失效的历史行，再把它关上
            self._ensure_history_snapshot(
                owner, key, str(old_value), str(old_origin or ""),
                str(old_updated or when), old_source_turn,
            )
        self._close_history(owner, key, when, relation, str(value))
        self._write(
            "INSERT INTO fact_history(owner, key, value, origin, source_turn, valid_from, "
            "valid_to, relation, superseded_by) VALUES(?, ?, ?, ?, ?, ?, NULL, ?, NULL)",
            (owner or "local", str(key), str(value), str(origin or ""), source_turn,
             when, relation),
        )

    def upsert_fact(
        self, owner: str, key: str, value: str, source_turn: str | None = None,
        origin: str | None = None, relation: str | None = None,
    ) -> bool:
        """记下/更新一条关于伙伴的事实。P2-A：值/来源变化时同步写 fact_history。

        当天状态类（今日节气 / 晚饭状态 / 正在做的事…）**拒绝写入** ——
        它们没有有效期，明天就会被当成今天。
        """
        owner = owner or "local"
        key = str(key or "").strip()[:40]
        value = str(value or "").strip()[:200]
        if not key or not value:
            return False
        if self._is_day_scoped(key):
            try:
                import config as _cfg

                _cfg.get_logger().info("拒绝写入当天状态：%s = %s", key, value[:30])
            except Exception:
                pass
            return False
        full = self._fact_key(owner, key)
        cur = self._rows(
            "SELECT value, updated_at, source_turn, COALESCE(origin,'') AS origin "
            "FROM facts WHERE key = ?", (full,),
        )
        old = cur[0] if cur else None
        old_value = str(old["value"]) if old else None
        old_origin = str(old.get("origin") or "") if old else ""
        now = self._now_str()
        kind = ""
        if old is None:
            kind = relation or "created"
        elif old_value != value:
            kind = relation or "updated"
        elif origin and str(origin) != old_origin:
            kind = "origin_changed"
        ok = self._write(
            "INSERT INTO facts(key, value, owner, updated_at, source_turn, origin) "
            "VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at, "
            "source_turn = COALESCE(excluded.source_turn, source_turn), "
            "origin = COALESCE(excluded.origin, origin)",
            (full, value, owner, now, source_turn, origin),
        )
        if ok is None:
            return False
        if kind:
            try:
                self._append_fact_history(
                    owner, key, value, str(origin or old_origin or ""), source_turn,
                    now, kind, old_value=old_value, old_origin=old_origin,
                    old_updated=str(old.get("updated_at") or now) if old else "",
                    old_source_turn=old.get("source_turn") if old else None,
                )
            except Exception as exc:
                config.get_logger().warning("写事实历史失败（忽略）：%s", exc)
        return True

    def set_fact_status(self, owner: str, key: str, status: str = "settled") -> bool:
        """改一条事实的状态（open / settled）。

        「settled」= 这件事她已经问过、他也答了：不再往提示词里当新事情塞。
        upsert_fact 不动 status，所以合并/补记不会把结过的账又打开。
        """
        key = str(key or "").strip()[:40]
        if not key:
            return False
        return (
            self._write(
                "UPDATE facts SET status = ?, last_mentioned = ? WHERE key = ?",
                (str(status or "open"), _now(), self._fact_key(owner, key)),
            )
            is not None
        )

    def list_facts(self, owner: str, limit: int = 40) -> list[dict]:
        """取出这个伙伴的所有事实（按最近更新在前）。"""
        rows = self._rows(
            "SELECT key, value, updated_at, source_turn, "
            "COALESCE(status,'open') AS status, COALESCE(mentions,0) AS mentions, "
            "COALESCE(origin,'') AS origin "
            "FROM facts WHERE owner = ? ORDER BY updated_at DESC LIMIT ?",
            (owner or "local", max(1, int(limit))),
        )
        out = []
        prefix = f"{owner or 'local'}::"
        for row in rows:
            raw_key = str(row["key"])
            out.append(
                {
                    "key": raw_key[len(prefix):] if raw_key.startswith(prefix) else raw_key,
                    "value": row["value"],
                    "updated_at": row.get("updated_at"),
                    "source_turn": row.get("source_turn"),
                    "status": row.get("status") or "open",
                    "mentions": int(row.get("mentions") or 0),
                    "origin": str(row.get("origin") or ""),
                }
            )
        return out

    def list_fact_history(self, owner: str, key: str | None = None,
                          limit: int = 40, include_current: bool = True) -> list[dict]:
        """历史版本（按时间倒序）。默认包含当前值那一条（valid_to IS NULL）。"""
        owner = owner or "local"
        sql = (
            "SELECT id, owner, key, value, COALESCE(origin,'') AS origin, source_turn, "
            "valid_from, valid_to, COALESCE(relation,'') AS relation, superseded_by "
            "FROM fact_history WHERE owner = ?"
        )
        params: list = [owner]
        if key is not None:
            sql += " AND key = ?"
            params.append(str(key))
        if not include_current:
            sql += " AND valid_to IS NOT NULL"
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, int(limit)))
        rows = self._rows(sql, tuple(params))
        return [
            {
                "id": int(r["id"]), "key": r["key"], "value": r["value"],
                "origin": str(r.get("origin") or ""), "source_turn": r.get("source_turn"),
                "valid_from": r.get("valid_from"), "valid_to": r.get("valid_to"),
                "relation": str(r.get("relation") or ""),
                "superseded_by": r.get("superseded_by"),
            }
            for r in rows
        ]

    def restore_fact(self, owner: str, key: str, history_id: int | None = None) -> bool:
        """把某个历史版本恢复成当前值（写一条 relation=restored 的新历史）。"""
        owner = owner or "local"
        hist = self.list_fact_history(owner, key=key, limit=100)
        if not hist:
            return False
        row = None
        if history_id is not None:
            row = next((h for h in hist if h["id"] == int(history_id)), None)
        else:
            closed = [h for h in hist if h.get("valid_to")]
            row = closed[0] if closed else None
        if row is None:
            return False
        return self.upsert_fact(
            owner, key, row["value"], origin=row.get("origin") or None, relation="restored",
        )

    def delete_fact(self, owner: str, key: str) -> bool:
        owner = owner or "local"
        key = str(key or "").strip()[:40]
        full = self._fact_key(owner, key)
        ok = self._write("DELETE FROM facts WHERE key = ?", (full,))
        if ok is None:
            return False
        try:
            self._close_history(owner, key, self._now_str(), "deleted", None)
        except Exception as exc:
            config.get_logger().warning("关闭事实历史失败（忽略）：%s", exc)
        return True

    def count_facts(self, owner: str) -> int:
        rows = self._rows("SELECT COUNT(1) AS n FROM facts WHERE owner = ?", (owner or "local",))
        return int(rows[0]["n"]) if rows else 0

    def _backfill_fact_history(self) -> None:
        """老库兼容：给当前 facts 补一条未失效的历史快照（幂等）。"""
        rows = self._rows(
            "SELECT key, value, owner, updated_at, source_turn, COALESCE(origin,'') AS origin "
            "FROM facts"
        )
        for r in rows or []:
            owner = str(r.get("owner") or "local")
            raw_key = str(r.get("key") or "")
            prefix = f"{owner}::"
            key = raw_key[len(prefix):] if raw_key.startswith(prefix) else raw_key
            if not key:
                continue
            open_rows = self._rows(
                "SELECT id, value, COALESCE(origin,'') AS origin FROM fact_history "
                "WHERE owner = ? AND key = ? AND valid_to IS NULL ORDER BY id DESC LIMIT 1",
                (owner, key),
            )
            if open_rows:
                o = open_rows[0]
                if str(o.get("value") or "") == str(r.get("value") or "") and \
                        str(o.get("origin") or "") == str(r.get("origin") or ""):
                    continue
                when = self._now_str()
                self._close_history(owner, key, when, "snapshot", str(r.get("value") or ""))
            self._write(
                "INSERT INTO fact_history(owner, key, value, origin, source_turn, valid_from, "
                "valid_to, relation, superseded_by) VALUES(?, ?, ?, ?, ?, ?, NULL, ?, NULL)",
                (owner, key, str(r.get("value") or ""), str(r.get("origin") or ""),
                 r.get("source_turn"), str(r.get("updated_at") or self._now_str()), "snapshot"),
            )

    # ---------------- 她的日记 ----------------
    def save_diary(
        self, owner: str, day: str, kind: str, title: str, body: str
    ) -> int:
        """存一篇日记（同一天同类型只留一篇：重复写会覆盖前一篇）。"""
        owner = owner or "local"
        body = (body or "").strip()
        if not day or not body:
            return 0
        kind = kind if kind in ("daily", "weekly") else "daily"
        rowid = self._write(
            "REPLACE INTO diary(owner, day, kind, title, body, created_at) VALUES(?, ?, ?, ?, ?, ?)",
            (owner, day, kind, (title or "").strip()[:255], body, _now()),
        )
        return int(rowid or 0)

    def list_diary(self, owner: str, limit: int = 30) -> list[dict]:
        rows = self._rows(
            "SELECT id, day, kind, title, body, created_at FROM diary WHERE owner = ? "
            "ORDER BY day DESC LIMIT ?",
            (owner or "local", max(1, int(limit))),
        )
        return [dict(r) for r in rows]

    def get_diary(self, owner: str, day: str, kind: str = "daily") -> dict | None:
        rows = self._rows(
            "SELECT id, day, kind, title, body, created_at FROM diary "
            "WHERE owner = ? AND day = ? AND kind = ?",
            (owner or "local", day, kind),
        )
        return dict(rows[0]) if rows else None

    def delete_diary(self, diary_id: int, owner: str) -> bool:
        return (
            self._write(
                "DELETE FROM diary WHERE id = ? AND owner = ?", (int(diary_id), owner or "local")
            )
            is not None
        )

    def count_diary(self, owner: str, kind: str | None = None) -> int:
        if kind:
            rows = self._rows(
                "SELECT COUNT(1) AS n FROM diary WHERE owner = ? AND kind = ?",
                (owner or "local", kind),
            )
        else:
            rows = self._rows("SELECT COUNT(1) AS n FROM diary WHERE owner = ?", (owner or "local",))
        return int(rows[0]["n"]) if rows else 0

    # ---------------- 她的收藏 ----------------
    # 她说"这个人家记住了"时存进来的东西（歌、句子、网页、你送的东西）
    def add_favorite(
        self,
        owner: str,
        content: str,
        kind: str = "thing",
        note: str = "",
        source: str = "",
    ) -> int:
        text = (content or "").strip()[:200]
        if not text:
            return 0
        # 去重：同样内容不再重复存（返回已有 id）
        existing = self.find_favorite(owner, text)
        if existing:
            return int(existing["id"] or 0)
        rowid = self._write(
            "INSERT INTO favorites(owner, kind, content, note, source, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (owner or "local", (kind or "thing")[:24], text, (note or "")[:400], (source or "")[:64], _now()),
        )
        return int(rowid or 0)

    def list_favorites(self, owner: str, limit: int = 30) -> list[dict]:
        return self._rows(
            "SELECT id, owner, kind, content, note, source, created_at FROM favorites "
            "WHERE owner = ? ORDER BY id DESC LIMIT ?",
            (owner or "local", int(limit)),
        )

    def delete_favorite(self, favorite_id: int, owner: str) -> bool:
        return (
            self._write(
                "DELETE FROM favorites WHERE id = ? AND owner = ?",
                (int(favorite_id), owner or "local"),
            )
            is not None
        )

    def count_favorites(self, owner: str) -> int:
        rows = self._rows("SELECT COUNT(1) AS n FROM favorites WHERE owner = ?", (owner or "local",))
        return int(rows[0]["n"]) if rows else 0

    def find_favorite(self, owner: str, content: str) -> dict | None:
        """去重：同样的内容不再重复存。"""
        rows = self._rows(
            "SELECT id, content FROM favorites WHERE owner = ? AND content = ? LIMIT 1",
            (owner or "local", (content or "").strip()[:200]),
        )
        return rows[0] if rows else None

    # ---------------- 会话 ----------------
    # 所有会话级方法都接受可选的 owner：不传时用实例自己的 owner（桌面版行为不变），
    # 传了就按那个 owner 隔离（API 多用户场景）。
    def _owner_of(self, owner: str | None) -> str:
        return owner or self.owner

    def session_exists(self, session_id: str | None, owner: str | None = None) -> bool:
        if not session_id:
            return False
        if owner is None:
            return bool(self._rows("SELECT 1 FROM sessions WHERE id = ? LIMIT 1", (session_id,)))
        return bool(
            self._rows(
                "SELECT 1 FROM sessions WHERE id = ? AND owner = ? LIMIT 1",
                (session_id, self._owner_of(owner)),
            )
        )

    def owns(self, session_id: str | None, owner: str | None) -> bool:
        """这个会话是否属于该用户（多用户隔离的入口校验）。"""
        return self.session_exists(session_id, owner=owner)

    def owner_of(self, session_id: str | None) -> str:
        """这个会话属于谁（查不到就当 local）。"""
        if not session_id:
            return "local"
        try:
            rows = self._rows("SELECT owner FROM sessions WHERE id = ? LIMIT 1", (session_id,))
        except Exception:
            return "local"
        if not rows:
            return "local"
        return str(rows[0].get("owner") or "local")

    def create_session(
        self,
        title: str | None = None,
        created_at: str | None = None,
        owner: str | None = None,
    ) -> str:
        session_id = uuid.uuid4().hex[:12]
        stamp = created_at or _now()
        title = (title or "").strip() or f"会话 {stamp[5:16]}"
        self._write(
            "INSERT INTO sessions(id, title, owner, created_at, updated_at, archived) "
            "VALUES(?, ?, ?, ?, ?, 0)",
            (session_id, title[:60], self._owner_of(owner), stamp, stamp),
        )
        return session_id

    def list_sessions(
        self,
        include_archived: bool = False,
        owner: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict]:
        sql = """
            SELECT s.id, s.title, s.owner, s.created_at, s.updated_at,
                   (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count,
                   (SELECT content FROM messages m WHERE m.session_id = s.id ORDER BY m.id DESC LIMIT 1) AS preview
            FROM sessions s
            WHERE s.owner = ? AND s.archived = 0
            ORDER BY s.updated_at DESC, s.rowid DESC
        """
        if include_archived:
            sql = sql.replace("AND s.archived = 0", "")
        params: list = [self._owner_of(owner)]
        if limit:
            sql += " LIMIT ? OFFSET ?"
            params += [max(1, min(int(limit), 500)), max(0, int(offset or 0))]
        out = []
        for row in self._rows(sql, tuple(params)):
            item = dict(row)
            item["message_count"] = int(item.get("message_count") or 0)
            out.append(item)
        return out

    def get_session(self, session_id: str, owner: str | None = None) -> dict | None:
        if owner is None:
            rows = self._rows("SELECT * FROM sessions WHERE id = ?", (session_id,))
        else:
            rows = self._rows(
                "SELECT * FROM sessions WHERE id = ? AND owner = ?",
                (session_id, self._owner_of(owner)),
            )
        return dict(rows[0]) if rows else None

    def ensure_default_session(self, owner: str | None = None) -> str:
        """没有会话就建一个「昔涟的专属频道」，否则返回最近更新的那个。"""
        sessions = self.list_sessions(owner=owner)
        if sessions:
            return sessions[0]["id"]
        return self.create_session(title=MAIN_TITLE, owner=owner)

    def rename_session(self, session_id: str, title: str, owner: str | None = None) -> bool:
        title = (title or "").strip()
        if not title:
            return False
        if owner is not None and not self.owns(session_id, owner):
            return False
        return self._write(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
            (title[:60], _now(), session_id),
        ) is not None

    def auto_title(self, session_id: str, first_user_message: str) -> bool:
        """会话还是默认标题时，用第一句话给它起个名字。"""
        session = self.get_session(session_id)
        if not session:
            return False
        title = (session.get("title") or "").strip()
        if title and title != DEFAULT_TITLE and not title.startswith("会话 "):
            return False
        clean = " ".join((first_user_message or "").split())
        if not clean:
            return False
        return self.rename_session(session_id, clean[:18])

    def touch_session(self, session_id: str) -> None:
        self._write("UPDATE sessions SET updated_at = ? WHERE id = ?", (_now(), session_id))

    def delete_session(self, session_id: str, owner: str | None = None) -> bool:
        if owner is not None and not self.owns(session_id, owner):
            return False
        ok = self._write("DELETE FROM messages WHERE session_id = ?", (session_id,)) is not None
        self._write("DELETE FROM summaries WHERE session_id = ?", (session_id,))
        ok = self._write("DELETE FROM sessions WHERE id = ?", (session_id,)) is not None and ok
        return ok

    # ---------------- 消息 ----------------
    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        turn_id: str | None = None,
        created_at: str | None = None,
        client_id: str | None = None,
        image_url: str | None = None,
    ) -> int:
        if role not in ("user", "assistant") or not session_id:
            return 0
        rowid = self._write(
            "INSERT INTO messages(session_id, role, content, turn_id, client_id, image_url, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (session_id, role, content or "", turn_id, client_id, image_url, created_at or _now()),
        )
        self.touch_session(session_id)
        # 她说的话里带情绪暗号（[love]/[comfort]/[smitten]/[like]）→ 收进"重话抽屉"。
        # 这一步故意放在存消息的必经之路上：电脑版、手机版、QQ 桥、主动关心，一处都不漏。
        if role == "assistant":
            try:
                import heavy as _heavy

                _heavy.note(content or "", session_id=session_id, owner=self.owner_of(session_id))
            except Exception:
                pass
        return int(rowid or 0)

    # ---------------- 幂等（防止"自动重试"导致重复消息） ----------------
    def find_reply_for_client_id(
        self,
        session_id: str,
        client_id: str,
        wait_seconds: float = 10.0,
        poll_seconds: float = 0.5,
    ) -> dict | None:
        """这次发送是否已经处理过？

        客户端重试时会带同一个 client_id。如果这条消息已经在库里：
        - 找到对应的回复 → 直接复用（不再调用模型，也不会重复插消息）
        - 还没生成回复 → 等一会儿（最多 wait_seconds），因为上一次请求可能还在跑
        返回 None 表示"没收到过，正常处理"。
        """
        if not session_id or not client_id:
            return None

        rows = self._rows(
            "SELECT id, turn_id FROM messages WHERE session_id = ? AND client_id = ? "
            "AND role = 'user' ORDER BY id ASC LIMIT 1",
            (session_id, client_id),
        )
        if not rows:
            return None

        user_message_id = int(rows[0]["id"])
        turn_id = rows[0].get("turn_id")
        deadline = time.time() + max(0.0, wait_seconds)

        while True:
            if turn_id:
                reply = self._rows(
                    "SELECT id, content FROM messages WHERE session_id = ? AND role = 'assistant' "
                    "AND turn_id = ? ORDER BY id ASC LIMIT 1",
                    (session_id, turn_id),
                )
            else:
                reply = self._rows(
                    "SELECT id, content FROM messages WHERE session_id = ? AND role = 'assistant' "
                    "AND id > ? ORDER BY id ASC LIMIT 1",
                    (session_id, user_message_id),
                )
            if reply:
                return {
                    "user_message_id": user_message_id,
                    "turn_id": turn_id,
                    "text": reply[0].get("content") or "",
                    "waited": False,
                }
            if time.time() >= deadline:
                return {
                    "user_message_id": user_message_id,
                    "turn_id": turn_id,
                    "text": None,
                    "waited": True,
                }
            time.sleep(poll_seconds)

    def get_messages(self, session_id: str, limit: int | None = None) -> list[dict]:
        if limit and limit > 0:
            rows = self._rows(
                "SELECT id, role, content, turn_id, image_url, created_at FROM messages "
                "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, int(limit)),
            )
            rows.reverse()
        else:
            rows = self._rows(
                "SELECT id, role, content, turn_id, image_url, created_at FROM messages "
                "WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            )
        return [dict(r) for r in rows]

    def count_messages(self, session_id: str) -> int:
        rows = self._rows("SELECT COUNT(*) AS n FROM messages WHERE session_id = ?", (session_id,))
        return int(rows[0]["n"]) if rows else 0

    def count_all_messages(self) -> int:
        rows = self._rows("SELECT COUNT(*) AS n FROM messages")
        return int(rows[0]["n"]) if rows else 0

    def last_message_id(self, session_id: str) -> int:
        rows = self._rows("SELECT MAX(id) AS m FROM messages WHERE session_id = ?", (session_id,))
        return int(rows[0]["m"] or 0) if rows else 0

    def clear_messages(self, session_id: str) -> int:
        before = self.count_messages(session_id)
        self._write("DELETE FROM messages WHERE session_id = ?", (session_id,))
        self._write("DELETE FROM summaries WHERE session_id = ?", (session_id,))
        self.touch_session(session_id)
        return before

    # ---------------- 阶段性总结 ----------------
    def get_summaries(self, session_id: str, limit: int = 3) -> list[dict]:
        rows = self._rows(
            "SELECT id, text, turn_id, covered_message_id, created_at FROM summaries "
            "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, max(1, int(limit))),
        )
        items = [dict(r) for r in rows]
        items.reverse()
        return items

    def list_recent_summaries(self, owner: str, limit: int = 8) -> list[dict]:
        """跨会话取最近的阶段性总结（按 owner 过滤）。

        recall_tool 用它翻「中期摘要」；原来调的 get_recent_summaries
        从未存在过，异常被吞，摘要回访一直是空的。
        """
        rows = self._rows(
            "SELECT s.id, s.session_id, s.text, s.created_at FROM summaries s "
            "JOIN sessions ss ON ss.id = s.session_id "
            "WHERE ss.owner = ? ORDER BY s.id DESC LIMIT ?",
            (owner or "local", max(1, int(limit))),
        )
        items = [dict(r) for r in rows]
        items.reverse()
        return items

    def count_summaries(self, session_id: str | None = None) -> int:
        if session_id:
            rows = self._rows("SELECT COUNT(*) AS n FROM summaries WHERE session_id = ?", (session_id,))
        else:
            rows = self._rows("SELECT COUNT(*) AS n FROM summaries")
        return int(rows[0]["n"]) if rows else 0

    def last_covered_message_id(self, session_id: str) -> int:
        rows = self._rows(
            "SELECT MAX(covered_message_id) AS m FROM summaries WHERE session_id = ?", (session_id,)
        )
        return int(rows[0]["m"] or 0) if rows else 0

    def add_summary(
        self,
        session_id: str,
        text: str,
        covered_message_id: int,
        turn_id: str | None = None,
        created_at: str | None = None,
    ) -> bool:
        text = strip_thinking(str(text or ""))
        if not text or not session_id:
            return False
        return self._write(
            "INSERT INTO summaries(session_id, text, turn_id, covered_message_id, created_at) "
            "VALUES(?, ?, ?, ?, ?)",
            (session_id, text, turn_id, int(covered_message_id or 0), created_at or _now()),
        ) is not None

    # ---------------- 旧数据迁移（只读旧文件） ----------------
    def migrate_legacy(self) -> dict:
        """把 chat_history.json / summaries_v2.json 一次性导入，原文件不动。"""
        result = {"migrated": False, "messages": 0, "summaries": 0, "session_id": None, "reason": ""}
        if self.get_meta("legacy_migrated") == "1":
            result["reason"] = "already_migrated"
            return result

        try:
            if self.count_all_messages() == 0 and config.CHAT_HISTORY_FILE.is_file():
                raw = config.load_json(config.CHAT_HISTORY_FILE, [])
                items = []
                if isinstance(raw, list):
                    for entry in raw:
                        if (
                            isinstance(entry, dict)
                            and entry.get("role") in ("user", "assistant")
                            and isinstance(entry.get("content"), str)
                        ):
                            items.append(entry)
                if items:
                    try:
                        stamp = datetime.datetime.fromtimestamp(
                            config.CHAT_HISTORY_FILE.stat().st_mtime
                        ).strftime("%Y-%m-%d %H:%M:%S")
                    except OSError:
                        stamp = _now()

                    session_id = self.create_session(
                        title="默认会话（导入自 chat_history.json）", created_at=stamp
                    )
                    for entry in items:
                        self.add_message(session_id, entry["role"], entry["content"], created_at=stamp)

                    result.update(migrated=True, session_id=session_id, messages=len(items))
                    self.set_meta("legacy_session_id", session_id)

                    covered = self.last_message_id(session_id)
                    entries = config.load_json(config.SUMMARY_LOG_FILE, [])
                    if isinstance(entries, list):
                        for entry in entries:
                            text = entry.get("text") if isinstance(entry, dict) else entry
                            turn_id = entry.get("turn_id") if isinstance(entry, dict) else None
                            if self.add_summary(session_id, str(text or ""), covered, turn_id=turn_id):
                                result["summaries"] += 1

                    config.get_logger().info(
                        "已把旧记录导入会话库：%s 条消息 / %s 条总结（chat_history.json 原文件未改动）",
                        result["messages"],
                        result["summaries"],
                    )
            self.set_meta("legacy_migrated", "1")
        except Exception as exc:
            result["reason"] = f"error: {exc}"
            config.get_logger().warning("旧数据迁移失败：%s", exc)
        return result

    def legacy_session_id(self) -> str | None:
        return self.get_meta("legacy_session_id")

    # ---------------- 统计 ----------------
    def stats(self) -> dict:
        return {
            "mode": self.mode,
            "path": str(self.path),
            "owner": self.owner,
            "sessions": len(self.list_sessions()),
            "messages": self.count_all_messages(),
            "summaries": self.count_summaries(),
            "error": self.error,
        }


_store: SessionStore | None = None
_store_lock = threading.Lock()


def get_store() -> SessionStore:
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                instance = SessionStore()
                instance.init_schema()
                _store = instance
    return _store


store = get_store()

def checkpoint_wal(max_mb: float = 8.0, force: bool = False) -> None:
    """WAL 太大就收敛（正常退出 / 启动时调用）。force=True 无条件收。"""
    try:
        db = Path(config.SESSION_DB)
        if str(db) == ":memory:" or not db.exists():
            return
        wal = db.with_name(db.name + "-wal")
        size_mb = wal.stat().st_size / (1024 * 1024) if wal.is_file() else 0.0
        if not force and size_mb < max_mb:
            return
        import sqlite3

        con = sqlite3.connect(str(db), timeout=10)
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            con.commit()
        finally:
            con.close()
        after = wal.stat().st_size / (1024 * 1024) if wal.is_file() else 0.0
        config.get_logger().info("WAL 收敛：%.2f MB → %.2f MB", size_mb, after)
    except Exception as exc:
        try:
            config.get_logger().warning("WAL 收敛失败：%s", exc)
        except Exception:
            pass
