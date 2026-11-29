"""政策知识摘要缓存（ADR-011）。

只缓存「政策原文切片 → 结构化事实摘要」，
不缓存文案正文、审核结果、问题拆解——保证每次生成的文案独立多样。

失效机制：key 包含 content_sha256 + 模型名，
政策更新或换模型自动失效，不会用旧知识。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "knowledge-cache-v1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_cache (
    cache_key     TEXT PRIMARY KEY,
    evidence_id   TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    model         TEXT NOT NULL,
    facts_json    TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    hit_count     INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_cache_evidence ON knowledge_cache(evidence_id);
"""


def make_cache_key(
    *, evidence_id: str, content_sha256: str, model: str
) -> str:
    """缓存 key：证据 ID + 内容哈希 + 模型。

    政策内容变了（哈希变）或模型换了 → 新 key，旧缓存自动失效。
    """

    raw = f"{evidence_id}|{content_sha256}|{model}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class KnowledgeCache:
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
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO schema_meta(key,value) VALUES(?,?)",
                ("schema_version", SCHEMA_VERSION),
            )

    def get(self, cache_key: str) -> list[dict] | None:
        """读缓存。命中会增加 hit_count。未命中返回 None。"""

        with self._connect() as conn:
            row = conn.execute(
                "SELECT facts_json FROM knowledge_cache WHERE cache_key=?",
                (cache_key,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE knowledge_cache SET hit_count=hit_count+1 "
                "WHERE cache_key=?",
                (cache_key,),
            )

        try:
            value = json.loads(row["facts_json"])
            return value if isinstance(value, list) else None
        except Exception:
            return None

    def put(
        self,
        cache_key: str,
        *,
        evidence_id: str,
        content_sha256: str,
        model: str,
        facts: list[dict],
    ) -> None:
        """写缓存。重复写入时更新内容。"""

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_cache (
                    cache_key, evidence_id, content_sha256, model,
                    facts_json, created_at, hit_count
                ) VALUES (?,?,?,?,?,?,0)
                ON CONFLICT(cache_key) DO UPDATE SET
                    facts_json=excluded.facts_json,
                    created_at=excluded.created_at
                """,
                (
                    cache_key,
                    evidence_id,
                    content_sha256,
                    model,
                    json.dumps(facts, ensure_ascii=False),
                    now,
                ),
            )

    def stats(self) -> dict:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS entries,
                       COALESCE(SUM(hit_count),0) AS hits
                FROM knowledge_cache
                """
            ).fetchone()
        return {
            "entries": row["entries"],
            "total_hits": row["hits"],
            "note": "缓存的是政策事实摘要，不是文案正文",
        }


__all__ = ["KnowledgeCache", "make_cache_key", "SCHEMA_VERSION"]
