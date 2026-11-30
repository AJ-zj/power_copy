"""业务评分台账（Task 1：业务评审打分数据层）。

人工评审对文案打三个 1-5 分的维度，并计算加权分：
    weighted_score = fact*0.3 + evidence*0.3 + readability*0.4

事实约束：
- 同一 (article_id, reviewer) 重复提交是更新，不是新增行。
- config_hash 可空：老文章没有版本哈希，不造假、不补造。
- veto 命中即不合格，聚合统计时排除，不能被加权分掩盖。

独立 SQLite 表 business_reviews，不改 review_logs、不改 articles 表结构。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "business-review-v1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS business_reviews (
    review_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id         TEXT NOT NULL,
    config_hash        TEXT,
    reviewer           TEXT NOT NULL,
    fact_score         INTEGER NOT NULL,
    evidence_score     INTEGER NOT NULL,
    readability_score  INTEGER NOT NULL,
    weighted_score     REAL NOT NULL,
    veto               INTEGER NOT NULL DEFAULT 0,
    veto_reason        TEXT NOT NULL DEFAULT '',
    note               TEXT NOT NULL DEFAULT '',
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    UNIQUE(article_id, reviewer)
);

CREATE INDEX IF NOT EXISTS idx_br_hash ON business_reviews(config_hash);
"""


def weighted(fact: int, evidence: int, readability: int) -> float:
    """加权分：fact*0.3 + evidence*0.3 + readability*0.4，保留两位。"""
    return round(fact * 0.3 + evidence * 0.3 + readability * 0.4, 2)


class BusinessReviewRequest(BaseModel):
    """单条人工评审提交；三个维度均为 1-5 整数，多余字段一律拒绝。"""

    model_config = ConfigDict(extra="forbid")

    reviewer: str
    fact_score: int = Field(ge=1, le=5)
    evidence_score: int = Field(ge=1, le=5)
    readability_score: int = Field(ge=1, le=5)
    veto: bool = False
    veto_reason: str = ""
    note: str = ""


class BusinessReviewLedger:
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

    def submit(
        self,
        article_id: str,
        req: BusinessReviewRequest,
        config_hash: str | None,
    ) -> dict:
        """提交/更新一条评审。同一 (article_id, reviewer) 幂等更新。

        config_hash 为 None 时存 NULL（老文章没有版本哈希，不补造）。
        返回落库后的整行 dict。
        """
        now = datetime.now(timezone.utc).isoformat()
        score = weighted(req.fact_score, req.evidence_score, req.readability_score)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO business_reviews (
                    article_id, config_hash, reviewer,
                    fact_score, evidence_score, readability_score, weighted_score,
                    veto, veto_reason, note, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(article_id, reviewer) DO UPDATE SET
                    config_hash = excluded.config_hash,
                    fact_score = excluded.fact_score,
                    evidence_score = excluded.evidence_score,
                    readability_score = excluded.readability_score,
                    weighted_score = excluded.weighted_score,
                    veto = excluded.veto,
                    veto_reason = excluded.veto_reason,
                    note = excluded.note,
                    updated_at = excluded.updated_at
                """,
                (
                    article_id,
                    config_hash,
                    req.reviewer,
                    req.fact_score,
                    req.evidence_score,
                    req.readability_score,
                    score,
                    int(bool(req.veto)),
                    req.veto_reason,
                    req.note,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM business_reviews WHERE article_id=? AND reviewer=?",
                (article_id, req.reviewer),
            ).fetchone()
        return dict(row)

    def get(self, article_id: str) -> list[dict]:
        """某篇文章的全部评审行（含否决行），按 review_id 升序。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM business_reviews WHERE article_id=? ORDER BY review_id",
                (article_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_all(self) -> list[dict]:
        """全表评审行，按 review_id 升序。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM business_reviews ORDER BY review_id"
            ).fetchall()
        return [dict(r) for r in rows]

    def score_for_hash(self, config_hash: str) -> dict:
        """按版本哈希聚合：只统计 veto=0 的行。

        返回 {"count": int, "avg_score": float|None, "veto_count": int}。
        count/avg_score 不含否决行；veto_count 单独计否决行数。
        config_hash 为 NULL 的老文章不参与任何哈希聚合。
        """
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(CASE WHEN veto=0 THEN 1 END) AS count,
                    AVG(CASE WHEN veto=0 THEN weighted_score END) AS avg_score,
                    SUM(CASE WHEN veto=1 THEN 1 ELSE 0 END) AS veto_count
                FROM business_reviews
                WHERE config_hash=?
                """,
                (config_hash,),
            ).fetchone()
        avg = row["avg_score"]
        return {
            "count": int(row["count"] or 0),
            "avg_score": round(avg, 2) if avg is not None else None,
            "veto_count": int(row["veto_count"] or 0),
        }


__all__ = ["BusinessReviewLedger", "BusinessReviewRequest", "weighted", "SCHEMA_VERSION"]
