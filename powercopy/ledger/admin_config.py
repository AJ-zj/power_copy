"""管理后台配置中心：采集源与运行设置。

设计
----
- `sources`：采集源注册表（含 confirmed 开关——未确认的渠道调度器不抓）
- `settings`：键值配置（模型、预算、生成限制）

与既有代码的关系
----------------
- 采集源确认状态与 `config/ingestion_approval.json` **互补**：
  approval 是"操作员对该 URL 的采集确认"，这里的 confirmed 是
  "项总/管理员对该渠道的启用决策"。两者都通过才采集。
- 模型/预算配置与 `.env` 分工：`.env` 存密钥（绝不入库），
  这里存非敏感运行参数。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = "admin-config-v1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    source_key     TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    allowed_host   TEXT NOT NULL,
    target_key     TEXT NOT NULL,
    url            TEXT NOT NULL,
    content_kind   TEXT NOT NULL DEFAULT 'policy',
    frequency      TEXT NOT NULL DEFAULT 'weekly',
    enabled        INTEGER NOT NULL DEFAULT 1,
    confirmed      INTEGER NOT NULL DEFAULT 0,
    confirmed_note TEXT NOT NULL DEFAULT '',
    note           TEXT NOT NULL DEFAULT '',
    last_success_at TEXT,
    last_status    TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    category   TEXT NOT NULL DEFAULT 'general',
    label      TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
"""


class AdminConfig:
    """管理后台配置中心（SQLite）。"""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init(self) -> None:
        import json
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO schema_meta(key,value) VALUES(?,?)",
                ("schema_version", SCHEMA_VERSION),
            )
            defaults = [
                ("model.name", "glm-5.3", "model", "生成模型"),
                ("model.mode", "mock", "model", "运行模式 mock/live"),
                ("model.max_api_attempts", "12", "model", "单任务最大调用次数"),
                ("model.max_known_tokens", "60000", "model", "单任务 token 上限"),
                ("budget.daily_requests", "200", "budget", "每日请求上限"),
                ("budget.daily_tokens", "2000000", "budget", "每日 token 上限"),
                ("generation.target_chars", "800", "generation", "目标字数"),
                ("generation.max_revisions", "1", "generation", "自动修订次数"),
                ("generation.chars_per_second", "4", "generation", "口播语速（字/秒）"),
            ]
            for key, value, category, label in defaults:
                conn.execute(
                    "INSERT OR IGNORE INTO settings(key,value,category,label,updated_at) "
                    "VALUES(?,?,?,?,?)",
                    (key, value, category, label, now),
                )
            conn.execute(
                "INSERT OR IGNORE INTO schema_meta(key,value) VALUES(?,?)",
                ("seeded", json.dumps(True)),
            )

    # ---------------------------------------------------------------- 采集源

    def add_source(
        self,
        *,
        source_key: str,
        name: str,
        allowed_host: str,
        target_key: str,
        url: str,
        content_kind: str = "policy",
        frequency: str = "weekly",
        enabled: bool = True,
        confirmed: bool = False,
        confirmed_note: str = "",
        note: str = "",
    ) -> None:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        if frequency not in ("daily", "weekly", "manual"):
            raise ValueError(f"非法频率：{frequency}")
        if content_kind not in ("policy", "index", "market_news"):
            raise ValueError(f"非法类型：{content_kind}")

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sources (
                    source_key, name, allowed_host, target_key, url,
                    content_kind, frequency, enabled, confirmed,
                    confirmed_note, note, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    source_key, name, allowed_host, target_key, url,
                    content_kind, frequency, int(enabled), int(confirmed),
                    confirmed_note[:300], note[:300], now, now,
                ),
            )

    def list_sources(self, *, include_unconfirmed: bool = True) -> list[dict]:
        sql = "SELECT * FROM sources"
        if not include_unconfirmed:
            sql += " WHERE confirmed=1 AND enabled=1"
        sql += " ORDER BY confirmed DESC, source_key"
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]

    def get_source(self, source_key: str, target_key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sources WHERE source_key=? AND target_key=?",
                (source_key, target_key),
            ).fetchone()
        return dict(row) if row else None

    def set_source_enabled(self, source_key: str, target_key: str, enabled: bool) -> bool:
        from datetime import datetime, timezone

        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE sources SET enabled=?, updated_at=? "
                "WHERE source_key=? AND target_key=?",
                (int(enabled), datetime.now(timezone.utc).isoformat(),
                 source_key, target_key),
            )
        return cursor.rowcount > 0

    def confirm_source(
        self, source_key: str, target_key: str, *, note: str = ""
    ) -> bool:
        """管理员确认渠道可用（对应项总会议结论）。"""
        from datetime import datetime, timezone

        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE sources SET confirmed=1, confirmed_note=?, updated_at=? "
                "WHERE source_key=? AND target_key=?",
                (note[:300], datetime.now(timezone.utc).isoformat(),
                 source_key, target_key),
            )
        return cursor.rowcount > 0

    def record_fetch_status(
        self, source_key: str, target_key: str, *, status: str, ok: bool
    ) -> None:
        """记录最近一次采集探测/执行结果（供管理后台展示）。"""
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE sources SET last_status=?, last_success_at=?, updated_at=? "
                "WHERE source_key=? AND target_key=?",
                (
                    status[:120],
                    now if ok else None,
                    now,
                    source_key,
                    target_key,
                ),
            )

    def delete_source(self, source_key: str, target_key: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM sources WHERE source_key=? AND target_key=?",
                (source_key, target_key),
            )
        return cursor.rowcount > 0

    # ---------------------------------------------------------------- 设置

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key=?", (key,)
            ).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        from datetime import datetime, timezone

        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE settings SET value=?, updated_at=? WHERE key=?",
                (str(value), datetime.now(timezone.utc).isoformat(), key),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"未知配置项：{key}")

    def all_settings(self, category: str | None = None) -> list[dict]:
        sql = "SELECT key, value, category, label, updated_at FROM settings"
        params: list = []
        if category:
            sql += " WHERE category=?"
            params.append(category)
        sql += " ORDER BY category, key"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def import_from_builtin_sources(self) -> int:
        """把代码里内置的 3 个官方源导入配置中心（confirmed=0 待确认）。"""
        from powercopy.data.sources import build_source_registry

        registry = build_source_registry()
        count = 0
        for source_key in registry.list_sources():
            source = registry.get(source_key)
            for target in source.targets:
                self.add_source(
                    source_key=source_key,
                    name=source.name,
                    allowed_host=source.allowed_host,
                    target_key=target.target_key,
                    url=target.url,
                    content_kind=target.content_kind,
                    frequency="daily" if target.content_kind == "index" else "weekly",
                    enabled=True,
                    confirmed=False,
                    note="由内置注册表导入，待管理员确认",
                )
                count += 1
        return count


__all__ = ["AdminConfig", "SCHEMA_VERSION"]
