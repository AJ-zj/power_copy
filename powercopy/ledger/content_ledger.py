"""文案台账：文章、版本链、审核留痕。

核心设计
--------
1. **修订不覆盖**：每次生成/修订都是 `article_versions` 里新的一行，
   版本号递增。定稿用 `articles.final_version_id` 指向。
2. **审核留痕**：通过/驳回/补证据都写 `review_logs`，
   谁、何时、对哪个版本、做了什么、写了什么理由。
3. **费用入账**：每篇文章记录生成时的 tokens 与估算费用，
   从 CostStore 聚合而来。
4. **导出门槛**：只有 `status = approved` 的文章才允许导出口播稿。
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from pathlib import Path

SCHEMA_VERSION = "content-ledger-v1"

BEIJING = timezone(timedelta(hours=8))


class ArticleStatus(StrEnum):
    DRAFT = "draft"                    # 已生成，未审核
    PENDING_REVIEW = "pending_review"  # 已审核，待人工
    APPROVED = "approved"              # 人工通过（唯一可导出）
    REJECTED = "rejected"              # 人工驳回
    NEEDS_EVIDENCE = "needs_evidence"  # 要求补充证据
    FAILED = "failed"                  # 生成失败


_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS articles (
    article_id        TEXT PRIMARY KEY,
    topic             TEXT NOT NULL,
    title             TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'draft',
    target_chars      INTEGER NOT NULL DEFAULT 800,
    char_count        INTEGER NOT NULL DEFAULT 0,
    platform          TEXT NOT NULL DEFAULT 'wechat_mp',
    audience          TEXT NOT NULL DEFAULT '',
    final_version_id  TEXT,
    research_id       TEXT NOT NULL DEFAULT '',
    task_id           TEXT NOT NULL DEFAULT '',
    mode              TEXT NOT NULL DEFAULT 'mock',
    model_name        TEXT NOT NULL DEFAULT '',
    input_tokens      INTEGER,
    output_tokens     INTEGER,
    total_tokens      INTEGER,
    estimated_cost    TEXT,
    currency          TEXT NOT NULL DEFAULT 'CNY',
    beijing_day       TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_articles_day   ON articles(beijing_day);
CREATE INDEX IF NOT EXISTS idx_articles_status ON articles(status);

CREATE TABLE IF NOT EXISTS article_versions (
    version_id     TEXT PRIMARY KEY,
    article_id     TEXT NOT NULL REFERENCES articles(article_id),
    version_no     INTEGER NOT NULL,
    title          TEXT NOT NULL,
    body           TEXT NOT NULL,
    char_count     INTEGER NOT NULL,
    key_points_json TEXT NOT NULL DEFAULT '[]',
    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
    review_notes_json  TEXT NOT NULL DEFAULT '[]',
    version_kind   TEXT NOT NULL DEFAULT 'initial',
    created_at     TEXT NOT NULL,
    UNIQUE(article_id, version_no)
);

CREATE INDEX IF NOT EXISTS idx_versions_article ON article_versions(article_id);

CREATE TABLE IF NOT EXISTS review_logs (
    log_id      TEXT PRIMARY KEY,
    article_id  TEXT NOT NULL REFERENCES articles(article_id),
    version_id  TEXT NOT NULL,
    action      TEXT NOT NULL,
    reviewer    TEXT NOT NULL DEFAULT 'system',
    comment     TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_review_article ON review_logs(article_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _beijing_day(iso: str | None = None) -> str:
    dt = (
        datetime.fromisoformat(iso)
        if iso
        else datetime.now(timezone.utc)
    )
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(BEIJING).strftime("%Y-%m-%d")


class ContentLedger:
    """文案台账（SQLite）。"""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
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

    # ---------------------------------------------------------------- 创建

    def create_article(
        self,
        *,
        article_id: str,
        topic: str,
        title: str,
        body: str,
        task_id: str = "",
        research_id: str = "",
        target_chars: int = 800,
        platform: str = "wechat_mp",
        audience: str = "",
        mode: str = "mock",
        model_name: str = "",
        key_points: list | None = None,
        evidence_refs: list | None = None,
        review_notes: list | None = None,
        version_id: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        total_tokens: int | None = None,
        estimated_cost: str | None = None,
        auto_review: bool = False,
        auto_status: str = "",
        auto_reason: str = "",
    ) -> str:
        """登记一次生成结果：文章主行 + v1 版本行。"""

        now = _now()
        day = _beijing_day(now)
        char_count = len("".join(body.split()))
        status = ArticleStatus.PENDING_REVIEW if auto_review else ArticleStatus.DRAFT
        vid = version_id or f"ver-{hashlib12(article_id)}1"

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO articles (
                    article_id, topic, title, status, target_chars, char_count,
                    platform, audience, final_version_id, research_id, task_id,
                    mode, model_name, input_tokens, output_tokens, total_tokens,
                    estimated_cost, currency, beijing_day, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    article_id, topic, title, str(status), target_chars,
                    char_count, platform, audience, vid, research_id, task_id,
                    mode, model_name, input_tokens, output_tokens, total_tokens,
                    estimated_cost, "CNY", day, now, now,
                ),
            )
            conn.execute(
                """
                INSERT INTO article_versions (
                    version_id, article_id, version_no, title, body, char_count,
                    key_points_json, evidence_refs_json, review_notes_json,
                    version_kind, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    vid, article_id, 1, title, body, char_count,
                    json_dumps(key_points or []), json_dumps(evidence_refs or []),
                    json_dumps(review_notes or []),
                    "initial", now,
                ),
            )
            if auto_review:
                conn.execute(
                    """
                    INSERT INTO review_logs (
                        log_id, article_id, version_id, action, reviewer,
                        comment, created_at
                    ) VALUES (?,?,?,?,?,?,?)
                    """,
                    (
                        f"log-{hashlib12(article_id)}r1", article_id, vid,
                        "machine_review", "system",
                        (auto_reason or "机器审核")[:1000], now,
                    ),
                )
        return vid

    # ---------------------------------------------------------------- 版本

    def add_version(
        self,
        article_id: str,
        *,
        title: str,
        body: str,
        version_kind: str = "revision",
        key_points: list | None = None,
        evidence_refs: list | None = None,
        review_notes: list | None = None,
    ) -> str:
        """追加一个版本（修订/人工编辑），并把 final 指向它。"""

        now = _now()
        char_count = len("".join(body.split()))
        vid = f"ver-{hashlib12(article_id)}{self._next_version_no(article_id)}"

        with self._connect() as conn:
            row = conn.execute(
                "SELECT version_no FROM article_versions "
                "WHERE article_id=? ORDER BY version_no DESC LIMIT 1",
                (article_id,),
            ).fetchone()
            next_no = (row["version_no"] + 1) if row else 1
            vid = f"ver-{hashlib12(article_id)}{next_no}"

            conn.execute(
                """
                INSERT INTO article_versions (
                    version_id, article_id, version_no, title, body, char_count,
                    key_points_json, evidence_refs_json, review_notes_json,
                    version_kind, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    vid, article_id, next_no, title, body, char_count,
                    json_dumps(key_points or []), json_dumps(evidence_refs or []),
                    json_dumps(review_notes or []),
                    version_kind, now,
                ),
            )
            conn.execute(
                "UPDATE articles SET final_version_id=?, updated_at=? "
                "WHERE article_id=?",
                (vid, now, article_id),
            )
        return vid

    def _next_version_no(self, article_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(version_no) AS m FROM article_versions "
                "WHERE article_id=?",
                (article_id,),
            ).fetchone()
        return (row["m"] or 0) + 1

    def get_version(self, version_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM article_versions WHERE version_id=?",
                (version_id,),
            ).fetchone()
        return _row_version(row) if row else None

    def list_versions(self, article_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT version_id, version_no, title, char_count, "
                "version_kind, created_at FROM article_versions "
                "WHERE article_id=? ORDER BY version_no",
                (article_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- 查询

    def list_articles(
        self,
        *,
        status: str | None = None,
        keyword: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        sql = (
            "SELECT a.article_id, a.topic, a.title, a.status, a.char_count, "
            "a.platform, a.beijing_day, a.created_at, a.total_tokens, "
            "a.estimated_cost, a.mode, a.final_version_id, "
            "v.version_no AS final_version_no "
            "FROM articles a LEFT JOIN article_versions v "
            "ON a.final_version_id = v.version_id "
        )
        conditions, params = [], []
        if status:
            conditions.append("a.status = ?")
            params.append(status)
        if keyword:
            conditions.append("(a.title LIKE ? OR a.topic LIKE ?)")
            params.extend([f"%{keyword}%", f"%{keyword}%"])
        if conditions:
            sql += "WHERE " + " AND ".join(conditions) + " "
        sql += "ORDER BY a.created_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def get_article(self, article_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM articles WHERE article_id=?", (article_id,)
            ).fetchone()
            if not row:
                return None
            article = dict(row)
            final = conn.execute(
                "SELECT * FROM article_versions WHERE version_id=?",
                (article["final_version_id"] or "",),
            ).fetchone()
            logs = conn.execute(
                "SELECT * FROM review_logs WHERE article_id=? "
                "ORDER BY created_at",
                (article_id,),
            ).fetchall()
        article["final"] = _row_version(final) if final else None
        article["review_logs"] = [dict(l) for l in logs]
        return article

    # ---------------------------------------------------------------- 审核

    def review(
        self,
        article_id: str,
        *,
        action: str,
        reviewer: str = "",
        comment: str = "",
        version_id: str | None = None,
    ) -> None:
        """人工审核操作。action: approved / rejected / needs_evidence"""

        if action not in (
            ArticleStatus.APPROVED.value,
            ArticleStatus.REJECTED.value,
            ArticleStatus.NEEDS_EVIDENCE.value,
        ):
            raise ValueError(f"非法审核动作：{action}")

        now = _now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT final_version_id FROM articles WHERE article_id=?",
                (article_id,),
            ).fetchone()
            if not row:
                raise KeyError(f"文章不存在：{article_id}")
            vid = version_id or row["final_version_id"]

            conn.execute(
                "UPDATE articles SET status=?, updated_at=? WHERE article_id=?",
                (action, now, article_id),
            )
            conn.execute(
                """
                INSERT INTO review_logs (
                    log_id, article_id, version_id, action, reviewer,
                    comment, created_at
                ) VALUES (?,?,?,?,?,?,?)
                """,
                (
                    f"log-{hashlib12(article_id)}{now[-8:]}"
                    .replace(":", "").replace("-", "").replace(".", ""),
                    article_id, vid, action,
                    reviewer or "human", comment[:1000], now,
                ),
            )

    # ---------------------------------------------------------------- 导出

    def export_speech(
        self, article_id: str, *, chars_per_second: float = 4.0
    ) -> dict:
        """导出口播稿。仅 approved 状态可导出。"""

        article = self.get_article(article_id)
        if not article:
            raise KeyError(f"文章不存在：{article_id}")
        if article["status"] != ArticleStatus.APPROVED.value:
            raise PermissionError(
                "NOT_APPROVED：只有人工审核通过的文章才能导出口播稿"
            )
        final = article["final"] or {}
        body = final.get("body", "")
        char_count = len("".join(body.split()))
        seconds = round(char_count / max(chars_per_second, 0.1))
        return {
            "article_id": article_id,
            "title": final.get("title", ""),
            "body": body,
            "char_count": char_count,
            "estimated_seconds": seconds,
            "estimated_minutes": round(seconds / 60, 1),
            "reviewed_by": next(
                (
                    log["reviewer"]
                    for log in reversed(article["review_logs"])
                    if log["action"] == "approved"
                ),
                "",
            ),
            "exported_at": _now(),
        }

    # ---------------------------------------------------------------- 统计

    def stats(self, day: str | None = None) -> dict:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            by_status = dict(
                conn.execute(
                    "SELECT status, COUNT(*) FROM articles GROUP BY status"
                ).fetchall()
            )
            if day:
                row = conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(total_tokens),0) "
                    "FROM articles WHERE beijing_day=?",
                    (day,),
                ).fetchone()
                day_count, day_tokens = row[0], row[1]
            else:
                day_count, day_tokens = 0, 0
        return {
            "total_articles": total,
            "by_status": by_status,
            "today_articles": day_count,
            "today_tokens": day_tokens,
        }


# ---------------------------------------------------------------- 内部


def hashlib12(seed: str) -> str:
    import hashlib

    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def json_dumps(value) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def _row_version(row) -> dict:
    import json

    data = dict(row)
    for field in ("key_points_json", "evidence_refs_json", "review_notes_json"):
        raw = data.pop(field, "[]")
        try:
            data[field[:-5]] = json.loads(raw)
        except Exception:
            data[field[:-5]] = []
    return data


__all__ = ["ArticleStatus", "ContentLedger", "SCHEMA_VERSION"]
