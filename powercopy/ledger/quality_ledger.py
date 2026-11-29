"""生成质量指标台账（最小可用版）。

每次文案生成记录一行，回答一个问题：**效果好不好？**

记录的指标（全部来自已有数据，不需要新埋点）：
- 召回命中数：本次生成引用了多少条真实证据
- 引用校验通过率：审核通过引用数 / 要点数
- 是否拒答（aborted）
- 审核状态：passed / needs_revision / failed
- 模型名、耗时、token

存储独立 SQLite（storage/quality.db），不污染文案台账。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA_VERSION = "quality-metrics-v1"
BEIJING = timezone(timedelta(hours=8))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS generation_metrics (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id      TEXT NOT NULL UNIQUE,
    article_id      TEXT NOT NULL DEFAULT '',
    beijing_day     TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    model           TEXT NOT NULL DEFAULT '',
    mode            TEXT NOT NULL DEFAULT '',
    final_status    TEXT NOT NULL DEFAULT '',
    evidence_count  INTEGER NOT NULL DEFAULT 0,
    claims_total    INTEGER NOT NULL DEFAULT 0,
    claims_verified INTEGER NOT NULL DEFAULT 0,
    points_total    INTEGER NOT NULL DEFAULT 0,
    citations_ok    INTEGER NOT NULL DEFAULT 0,
    review_status   TEXT NOT NULL DEFAULT '',
    revision_used   INTEGER NOT NULL DEFAULT 0,
    aborted         INTEGER NOT NULL DEFAULT 0,
    duration_ms     INTEGER NOT NULL DEFAULT 0,
    total_tokens    INTEGER
);

CREATE INDEX IF NOT EXISTS idx_metrics_day ON generation_metrics(beijing_day);
"""


class QualityLedger:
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

    def record(self, **kw) -> None:
        """记录一次生成。request_id 幂等。"""
        now = datetime.now(timezone.utc).isoformat()
        day = datetime.now(timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d")

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO generation_metrics (
                    request_id, article_id, beijing_day, created_at,
                    model, mode, final_status, evidence_count,
                    claims_total, claims_verified, points_total, citations_ok,
                    review_status, revision_used, aborted, duration_ms, total_tokens
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    kw["request_id"],
                    kw.get("article_id", ""),
                    day,
                    now,
                    kw.get("model", ""),
                    kw.get("mode", ""),
                    kw.get("final_status", ""),
                    int(kw.get("evidence_count") or 0),
                    int(kw.get("claims_total") or 0),
                    int(kw.get("claims_verified") or 0),
                    int(kw.get("points_total") or 0),
                    int(kw.get("citations_ok") or 0),
                    kw.get("review_status", ""),
                    int(bool(kw.get("revision_used"))),
                    int(bool(kw.get("aborted"))),
                    int(kw.get("duration_ms") or 0),
                    kw.get("total_tokens"),
                ),
            )

    def summary(self, days: int = 7, limit: int = 10) -> dict:
        """最近 N 天汇总 + 最近记录。"""

        with self._connect() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM generation_metrics"
            ).fetchone()[0]
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS runs,
                    SUM(aborted) AS aborts,
                    AVG(evidence_count) AS avg_evidence,
                    AVG(claims_verified) AS avg_verified,
                    AVG(claims_total) AS avg_claims,
                    AVG(points_total) AS avg_points,
                    AVG(citations_ok) AS avg_citations_ok,
                    AVG(duration_ms) AS avg_duration,
                    SUM(total_tokens) AS total_tokens
                FROM generation_metrics
                WHERE beijing_day >= date(?, '-' || ? || ' day')
                """,
                (datetime.now(BEIJING).strftime("%Y-%m-%d"), days),
            ).fetchone()

            recent = conn.execute(
                """
                SELECT request_id, article_id, beijing_day, model, final_status,
                       evidence_count, claims_verified, claims_total,
                       points_total, citations_ok, review_status,
                       aborted, duration_ms, total_tokens
                FROM generation_metrics
                ORDER BY id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()

        d = dict(row) if row else {}
        runs = d.get("runs") or 0

        # 引用校验通过率：citations_ok / points_total
        points = d.get("avg_points") or 0
        ok = d.get("avg_citations_ok") or 0
        citation_rate = round(ok / points, 4) if points else None

        return {
            "total_all_time": total,
            "window_days": days,
            "runs_in_window": runs,
            "aborted_in_window": int(d.get("aborts") or 0),
            "avg_evidence_count": (
                round(d["avg_evidence"], 2)
                if d.get("avg_evidence") is not None else None
            ),
            "avg_claims_verified": (
                round(d["avg_verified"], 2)
                if d.get("avg_verified") is not None else None
            ),
            "avg_claims_total": (
                round(d["avg_claims"], 2)
                if d.get("avg_claims") is not None else None
            ),
            "citation_pass_rate": citation_rate,
            "avg_duration_ms": (
                round(d["avg_duration"])
                if d.get("avg_duration") is not None else None
            ),
            "total_tokens_in_window": int(d.get("total_tokens") or 0),
            "recent": [dict(r) for r in recent],
            "note": (
                "citation_pass_rate = 审核通过引用数/要点数；"
                "aborted=证据不足主动停止（不是故障）"
            ),
        }


__all__ = ["QualityLedger", "SCHEMA_VERSION"]
