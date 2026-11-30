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

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # 仅类型标注用；QualityLedger 运行时不依赖业务评分模块
    from powercopy.ledger.business_review import BusinessReviewLedger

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
    total_tokens    INTEGER,
    config_hash     TEXT NOT NULL DEFAULT '',
    prompt_versions TEXT NOT NULL DEFAULT '{}',
    is_eval         INTEGER NOT NULL DEFAULT 0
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
            # ADR-013：向后兼容旧库——补加版本字段（已存在则跳过）
            existing = {
                r[1] for r in conn.execute("PRAGMA table_info(generation_metrics)")
            }
            for col, ddl in (
                ("config_hash", "TEXT NOT NULL DEFAULT ''"),
                ("prompt_versions", "TEXT NOT NULL DEFAULT '{}'"),
                ("is_eval", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col not in existing:
                    conn.execute(
                        f"ALTER TABLE generation_metrics ADD COLUMN {col} {ddl}"
                    )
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
                    review_status, revision_used, aborted, duration_ms, total_tokens,
                    config_hash, prompt_versions, is_eval
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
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
                    kw.get("config_hash", ""),
                    json.dumps(kw.get("prompt_versions") or {}, ensure_ascii=False),
                    int(bool(kw.get("is_eval"))),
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


    def compare(
        self,
        config_hash_a: str,
        config_hash_b: str,
        *,
        reviews: "BusinessReviewLedger | None" = None,
    ) -> dict:
        """对比两个版本的关键指标（ADR-013）。

        返回每版的样本数、引用通过率、平均耗时、平均证据数，
        以及 B 相对 A 的差异，用于决定保留哪个版本。

        业务评分聚合由调用方注入 ``reviews``；不传时新增字段为 None/0，
        保持既有行为不变（评测 tag 对比等场景无需业务评分）。
        否决评分的排除由 score_for_hash 内部完成，此处只消费结果。
        """

        def stats(hash_value: str) -> dict:
            with self._connect() as conn:
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS runs,
                           SUM(aborted) AS aborts,
                           AVG(evidence_count) AS avg_evidence,
                           AVG(duration_ms) AS avg_duration,
                           AVG(total_tokens) AS avg_tokens,
                           AVG(points_total) AS avg_points,
                           AVG(citations_ok) AS avg_ok
                    FROM generation_metrics
                    WHERE config_hash=?
                    """,
                    (hash_value,),
                ).fetchone()
            d = dict(row)
            runs = d.get("runs") or 0
            points = d.get("avg_points") or 0
            ok = d.get("avg_ok") or 0
            return {
                "runs": runs,
                "aborted": int(d.get("aborts") or 0),
                "citation_pass_rate": round(ok / points, 4) if points else None,
                "avg_evidence": (
                    round(d["avg_evidence"], 2)
                    if d.get("avg_evidence") is not None else None
                ),
                "avg_duration_ms": (
                    round(d["avg_duration"])
                    if d.get("avg_duration") is not None else None
                ),
                "avg_tokens": (
                    round(d["avg_tokens"])
                    if d.get("avg_tokens") is not None else None
                ),
            }

        a = stats(config_hash_a)
        b = stats(config_hash_b)

        # 业务评分：调用方注入才聚合；否决行已由 score_for_hash 内部排除。
        for block, hash_value in ((a, config_hash_a), (b, config_hash_b)):
            s = (
                reviews.score_for_hash(hash_value)
                if reviews is not None
                else {"count": 0, "avg_score": None, "veto_count": 0}
            )
            block["business_score"] = s["avg_score"]
            block["business_review_count"] = s["count"]

        def delta(key: str):
            va, vb = a.get(key), b.get(key)
            if va is None or vb is None:
                return None
            return round(vb - va, 4)

        return {
            "a": {"config_hash": config_hash_a, **a},
            "b": {"config_hash": config_hash_b, **b},
            "delta": {
                "citation_pass_rate": delta("citation_pass_rate"),
                "avg_duration_ms": delta("avg_duration_ms"),
                "avg_tokens": delta("avg_tokens"),
                "avg_evidence": delta("avg_evidence"),
                "business_score": delta("business_score"),
            },
            "note": (
                "delta>0 表示 B 比 A 高；耗时/token 的 delta<0 才更好"
            ),
        }

    def version_stats(self) -> list[dict]:
        """按版本分组统计（线上任务，排除评测集）。"""

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT config_hash, prompt_versions,
                       COUNT(*) AS runs, SUM(aborted) AS aborts,
                       AVG(citations_ok*1.0/NULLIF(points_total,0)) AS citation_rate,
                       AVG(duration_ms) AS avg_duration,
                       AVG(total_tokens) AS avg_tokens,
                       MIN(created_at) AS first_seen,
                       MAX(created_at) AS last_seen
                FROM generation_metrics
                WHERE config_hash != '' AND is_eval=0
                GROUP BY config_hash
                ORDER BY last_seen DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]


__all__ = ["QualityLedger", "SCHEMA_VERSION"]
