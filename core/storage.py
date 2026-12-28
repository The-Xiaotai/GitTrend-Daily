"""SQLite 数据存储。

用三张表保存程序数据：
- settings：以 key-value 形式保存所有设置项（API Key、推荐数量等）。
- repos：按日期缓存每天抓取到的推荐项目。
- actions：记录用户行为（感兴趣 / 打开 / 提问），用于更新兴趣画像。

所有方法都尽量简单直接，方便初学者理解 SQLite 的基本用法。
"""
import datetime
import json
import os
import sqlite3
import threading
from typing import Any, List, Optional

from . import config


class Storage:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or config.DB_PATH
        if db_path is None:
            config.ensure_dirs()
        elif db_path != ":memory:":
            # 自定义数据库文件时只创建它所在的目录，方便测试和便携使用。
            parent = os.path.dirname(os.path.abspath(db_path))
            os.makedirs(parent, exist_ok=True)
        # check_same_thread=False：允许定时任务线程和主线程共用同一个连接
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10)
        self.conn.row_factory = sqlite3.Row  # 让查询结果可以按列名访问
        # 线程锁：多个线程共用同一连接时，串行化读写，避免并发冲突
        self._lock = threading.Lock()
        self._closed = False
        self._init_tables()

    def _ensure_open(self) -> None:
        """连接关闭后不再接受读写；调用前必须已经持有 self._lock。"""
        if self._closed:
            raise sqlite3.ProgrammingError("数据库连接已关闭")

    def _init_tables(self) -> None:
        """创建数据表（如果不存在）。"""
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS repos (
                date       TEXT PRIMARY KEY,
                data       TEXT,
                fetched_at TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS actions (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ts        TEXT,
                repo_name TEXT,
                action    TEXT
            )
            """
        )
        self.conn.commit()

    # ---------- 设置项 ----------
    def get_setting(self, key: str, default: Any = None) -> Any:
        """读取一个设置项，自动尝试按 JSON 还原类型。"""
        with self._lock:
            self._ensure_open()
            cur = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = cur.fetchone()
        if row is None or row["value"] is None:
            return default
        try:
            return json.loads(row["value"])
        except (json.JSONDecodeError, TypeError):
            return row["value"]  # 不是 JSON，按纯字符串返回

    def set_setting(self, key: str, value: Any) -> None:
        """写入（或覆盖）一个设置项，用 JSON 序列化保证类型不丢失。"""
        data = json.dumps(value, ensure_ascii=False)
        with self._lock:
            self._ensure_open()
            self.conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, data),
            )
            self.conn.commit()

    # ---------- 兴趣方向 ----------
    def get_interests(self) -> List[str]:
        """返回用户勾选的兴趣方向列表。"""
        return self.get_setting("interests", []) or []

    def set_interests(self, interests: List[str]) -> None:
        self.set_setting("interests", list(interests))

    # ---------- 每日项目缓存 ----------
    def save_repos(self, date_str: str, repos: List[Any], fetched_at: Optional[str] = None) -> None:
        """保存某一天的推荐项目（repos 需带 to_dict 方法）。"""
        data = json.dumps([r.to_dict() for r in repos], ensure_ascii=False)
        fetched_at = fetched_at or datetime.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._ensure_open()
            self.conn.execute(
                """
                INSERT INTO repos (date, data, fetched_at) VALUES (?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET data = excluded.data,
                                                 fetched_at = excluded.fetched_at
                """,
                (date_str, data, fetched_at),
            )
            self.conn.commit()

    def load_repos(self, date_str: str) -> Optional[List[dict]]:
        """读取某一天的推荐项目，返回字典列表；没有则返回 None。"""
        with self._lock:
            self._ensure_open()
            cur = self.conn.execute("SELECT data FROM repos WHERE date = ?", (date_str,))
            row = cur.fetchone()
        if row is None:
            return None
        try:
            data = json.loads(row["data"])
        except (json.JSONDecodeError, TypeError):
            return None
        return data if isinstance(data, list) else None

    # ---------- 行为记录（兴趣画像） ----------
    def record_action(self, repo_name: str, action: str, unique: bool = False) -> bool:
        """记录一次用户行为，返回是否真的新增了一条记录。

        unique=True 时，同一项目的同一种行为只记录一次，
        用于「感兴趣」按钮，防止重复点击把权重越加越高。
        """
        with self._lock:
            self._ensure_open()
            if unique:
                cur = self.conn.execute(
                    "SELECT 1 FROM actions WHERE repo_name = ? AND action = ? LIMIT 1",
                    (repo_name, action),
                )
                if cur.fetchone() is not None:
                    return False
            self.conn.execute(
                "INSERT INTO actions (ts, repo_name, action) VALUES (?, ?, ?)",
                (datetime.datetime.now().isoformat(timespec="seconds"), repo_name, action),
            )
            self.conn.commit()
            return True

    def has_action(self, repo_name: str, action: str) -> bool:
        """检查某个项目的某种行为是否已经记录过。"""
        with self._lock:
            self._ensure_open()
            cur = self.conn.execute(
                "SELECT 1 FROM actions WHERE repo_name = ? AND action = ? LIMIT 1",
                (repo_name, action),
            )
            return cur.fetchone() is not None

    def action_stats(self) -> dict:
        """按项目和动作统计行为次数，供兴趣画像更新使用。"""
        with self._lock:
            self._ensure_open()
            cur = self.conn.execute(
                "SELECT repo_name, action, COUNT(*) AS cnt FROM actions GROUP BY repo_name, action"
            )
            rows = cur.fetchall()
        result: dict = {}
        for row in rows:
            result.setdefault(row["repo_name"], {})[row["action"]] = row["cnt"]
        return result

    def close(self) -> None:
        """关闭连接；重复调用是安全的。"""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self.conn.close()
