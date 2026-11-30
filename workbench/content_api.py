"""文案库与管理后台 API。

路由分组
--------
- `/api/articles/...`   用户前端（文案库）：列表、详情、版本、审核、导出
- `/api/admin/...`      管理后台：采集源 CRUD、配置读写、运行报表

权限边界
--------
Admin 路由仅绑定本机回环访问（由 main.py 的 TrustedHost 与部署方式保证），
且不暴露任何密钥。文案审核写操作在此版本不鉴权（单机内网工具）。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from powercopy.cost.store import CostStore
from powercopy.data.scheduling import (
    Frequency,
    load_schedule,
    schedule_to_dict,
)
from powercopy.ledger import (
    AdminConfig,
    ArticleStatus,
    BusinessReviewLedger,
    BusinessReviewRequest,
    ContentLedger,
)

REVIEW_ACTIONS = (
    ArticleStatus.APPROVED.value,
    ArticleStatus.REJECTED.value,
    ArticleStatus.NEEDS_EVIDENCE.value,
)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(min_length=3, max_length=20)
    reviewer: str = Field(default="", max_length=60)
    comment: str = Field(default="", max_length=1000)
    version_id: str = Field(default="", max_length=64)


class SourceUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_key: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=120)
    allowed_host: str = Field(min_length=3, max_length=120)
    target_key: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=8, max_length=500)
    content_kind: str = Field(default="policy")
    frequency: str = Field(default="weekly")
    enabled: bool = True
    confirmed: bool = False
    confirmed_note: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=300)


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=300)


class SettingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str = Field(min_length=1, max_length=200)


def _resolve_config_hash(db_path: Path, article_id: str) -> str | None:
    """按 article_id 找最近一次非 eval 且有哈希的生成记录。

    - 只读打开（mode=ro URI），绝不建库、绝不写库。
    - 库不存在 → 返回 None（干净环境首次访问不能 500）。
    - generation_metrics 表不存在 → 返回 None。这一条不是多余的：
      `BusinessReviewLedger` 构造时会自建 quality.db（只建业务评分那几张表），
      所以文件往往存在但生成指标表还没有，只判 is_file() 会漏掉这种情形。
    - 失败关闭：只吞「表不存在」。库被锁 / 磁盘满等 OperationalError
      必须原样抛出——如果被吞成 None，本该有版本哈希的评分会静默存成 NULL，
      从此不进版本对比且无人知晓。
    - is_eval=1 的行是评测跑出来的，不能代表业务版本。
    - config_hash='' 是 ADR-013 之前的老行，跳过继续往前找。
    """
    import sqlite3

    if not db_path.is_file():
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        row = conn.execute(
            """
            SELECT config_hash FROM generation_metrics
            WHERE article_id=? AND is_eval=0 AND config_hash != ''
            ORDER BY id DESC LIMIT 1
            """,
            (article_id,),
        ).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            return None
        raise
    finally:
        conn.close()
    return row[0] if row else None


def build_articles_router(storage_dir: Path) -> APIRouter:
    ledger = ContentLedger(storage_dir / "content.db")
    # 业务评分独立实例：与 build_admin_router 各持一个，共享同一 sqlite 文件。
    reviews = BusinessReviewLedger(storage_dir / "quality.db")
    router = APIRouter(prefix="/articles", tags=["articles"])

    @router.get("")
    def list_articles(
        status: str | None = Query(default=None),
        keyword: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
    ):
        if status and status not in {s.value for s in ArticleStatus}:
            raise HTTPException(400, f"未知状态：{status}")
        rows = ledger.list_articles(status=status, keyword=keyword, limit=limit)
        return {"data": {"articles": rows, "count": len(rows)}}

    @router.get("/stats")
    def article_stats():
        return {"data": ledger.stats()}

    # ---- 业务评分（注意：两段路径必须注册在 `/{article_id}` 之前） ----

    @router.post("/{article_id}/business-review")
    def submit_business_review(article_id: str, payload: BusinessReviewRequest):
        """提交/更新一条业务评分。

        不校验文章是否存在：评审包里的文章可能是评测或历史数据，
        业务方仍要对它打分，卡 404 会挡掉真实需求。
        版本哈希从生成指标里取最近一次非评测记录，取不到就存 NULL。
        """
        config_hash = _resolve_config_hash(storage_dir / "quality.db", article_id)
        return {"data": reviews.submit(article_id, payload, config_hash)}

    @router.get("/{article_id}/business-review")
    def list_business_reviews(article_id: str):
        return {"data": {"reviews": reviews.get(article_id)}}

    @router.get("/{article_id}")
    def get_article(article_id: str):
        article = ledger.get_article(article_id)
        if not article:
            raise HTTPException(404, f"文章不存在：{article_id}")
        return {"data": article}

    @router.get("/{article_id}/versions")
    def list_versions(article_id: str):
        if not ledger.get_article(article_id):
            raise HTTPException(404, f"文章不存在：{article_id}")
        return {"data": {"versions": ledger.list_versions(article_id)}}

    @router.get("/{article_id}/versions/{version_id}")
    def get_version(article_id: str, version_id: str):
        version = ledger.get_version(version_id)
        if not version or version["article_id"] != article_id:
            raise HTTPException(404, "版本不存在")
        return {"data": version}

    @router.post("/{article_id}/review")
    def review_article(article_id: str, payload: ReviewRequest):
        if payload.action not in REVIEW_ACTIONS:
            raise HTTPException(
                400, f"非法审核动作，允许：{', '.join(REVIEW_ACTIONS)}"
            )
        try:
            ledger.review(
                article_id,
                action=payload.action,
                reviewer=payload.reviewer,
                comment=payload.comment,
                version_id=payload.version_id or None,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"data": {"ok": True, "action": payload.action}}

    @router.get("/{article_id}/export")
    def export_speech(
        article_id: str,
        chars_per_second: float = Query(default=4.0, ge=1.0, le=8.0),
    ):
        try:
            return {"data": ledger.export_speech(
                article_id, chars_per_second=chars_per_second
            )}
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    return router


def build_admin_router(project_root: Path, storage_dir: Path) -> APIRouter:
    admin = AdminConfig(storage_dir / "admin.db")
    cost = CostStore(storage_dir / "cost" / "cost.db")
    # 业务评分独立实例（与 build_articles_router 各自持有，不共享对象）。
    reviews = BusinessReviewLedger(storage_dir / "quality.db")
    router = APIRouter(prefix="/admin", tags=["admin"])

    # ---- 采集源 ----

    @router.get("/sources")
    def list_sources():
        return {"data": {"sources": admin.list_sources()}}


    @router.post("/sources")
    def add_source(payload: SourceUpsertRequest):
        try:
            admin.add_source(**payload.model_dump())
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"data": {"ok": True}}

    @router.get("/sources/health-check")
    def health_check():
        """实测每个渠道当前 HTTP 可达性并回填 last_status。

        这是**实时探测**，不是缓存的采集记录 —— 让管理后台能直接
        看到哪个渠道现在是好的、哪个已经失效（如 404）。
        """
        import ssl
        import urllib.request

        ctx = ssl.create_default_context()
        headers = {
            "User-Agent": "PowerCopyAgent/0.2 (policy fetcher; contact: internal)",
        }
        results = []
        for row in admin.list_sources():
            url = row["url"]
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                    code = resp.status
                    size = len(resp.read(2048))
                status = f"HTTP {code}"
                ok = code == 200
            except Exception as exc:
                code = getattr(exc, "code", None)
                status = f"HTTP {code}" if code else type(exc).__name__
                ok = False
                size = 0
            admin.record_fetch_status(
                row["source_key"], row["target_key"], status=status, ok=ok
            )
            results.append(
                {
                    "source_key": row["source_key"],
                    "target_key": row["target_key"],
                    "url": url,
                    "http_status": code,
                    "ok": ok,
                    "bytes": size,
                    "status": status,
                }
            )
        return {"data": {"results": results}}

    @router.get("/sources/{source_key}/{target_key}")
    def get_source(source_key: str, target_key: str):
        row = admin.get_source(source_key, target_key)
        if not row:
            raise HTTPException(404, "采集源不存在")
        return {"data": row}

    @router.post("/sources/{source_key}/{target_key}/confirm")
    def confirm_source(source_key: str, target_key: str, payload: ConfirmRequest):
        ok = admin.confirm_source(source_key, target_key, note=payload.note)
        if not ok:
            raise HTTPException(404, "采集源不存在")
        return {"ok": True}

    @router.post("/sources/{source_key}/{target_key}/toggle")
    def toggle_source(
        source_key: str, target_key: str, enabled: bool = Query(...)
    ):
        ok = admin.set_source_enabled(source_key, target_key, enabled)
        if not ok:
            raise HTTPException(404, "采集源不存在")
        return {"data": {"ok": True, "enabled": enabled}}

    @router.delete("/sources/{source_key}/{target_key}")
    def delete_source(source_key: str, target_key: str):
        ok = admin.delete_source(source_key, target_key)
        if not ok:
            raise HTTPException(404, "采集源不存在")
        return {"ok": True}

    @router.post("/sources/import-builtin")
    def import_builtin():
        count = admin.import_from_builtin_sources()
        return {"data": {"ok": True, "imported": count}}

    # ---- 配置 ----

    @router.get("/settings")
    def all_settings(category: str | None = Query(default=None)):
        settings = admin.all_settings(category=category)

        # ADR-012：模型配置以 .env 为唯一真相源。
        # admin.db 里的 model.name / model.mode 是历史遗留的摆设值，
        # 生成实际只读 .env。这里用 .env 覆盖显示，避免误导。
        import os
        from dotenv import load_dotenv

        env_path = project_root / ".env"
        if env_path.is_file():
            load_dotenv(env_path, override=False)
        real_model = os.getenv("LLM_MODEL", "")
        # live 是否可用由后端启动开关决定（见 content_runs_api.live_configured）
        live_enabled = os.getenv("POWERCOPY_WORKBENCH_ALLOW_LIVE", "") in (
            "1", "true", "True"
        )

        for row in settings:
            if row.get("key") == "model.name" and real_model:
                row["value"] = real_model
                row["readonly"] = True
                row["label"] = "生成模型（由 .env 控制）"
            elif row.get("key") == "model.mode":
                # 真实模式由前端每次选择 + 后端开关决定，不是固定值
                row["value"] = "live" if live_enabled else "mock（live 未启用）"
                row["readonly"] = True
                row["label"] = "运行模式（由请求与后端开关决定）"

        return {"data": {"settings": settings}}

    @router.put("/settings/{key}")
    def update_setting(key: str, payload: SettingUpdateRequest):
        # ADR-012：模型名/模式由 .env 控制，后台写入无效，直接拒绝。
        if key in ("model.name", "model.mode"):
            raise HTTPException(
                400,
                f"{key} 由 .env 控制，后台不可修改；请编辑 .env 并重启后端",
            )
        try:
            admin.set_setting(key, payload.value)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"data": {"ok": True, "key": key, "value": payload.value}}

    # ---- 评测集（ADR-014）：前端表单直接维护，无需改代码 ----

    @router.get("/eval-set")
    def get_eval_set():
        """读取当前评测集配置。"""
        from powercopy.eval.evalset import load_eval_set

        path = project_root / "config" / "eval_set.json"
        if not path.is_file():
            raise HTTPException(404, "评测集文件不存在")
        try:
            evalset = load_eval_set(path)
        except Exception as exc:
            raise HTTPException(400, f"评测集格式错误：{exc}") from exc
        return {"data": evalset.model_dump()}

    @router.put("/eval-set")
    def save_eval_set(payload: dict):
        """保存评测集配置。用 Pydantic 校验后再落盘，防止写坏文件。"""
        import json

        from powercopy.eval.evalset import EvalSet

        try:
            evalset = EvalSet.model_validate(payload)
        except Exception as exc:
            raise HTTPException(400, f"评测集格式错误：{exc}") from exc

        path = project_root / "config" / "eval_set.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(evalset.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {"data": {"ok": True, "cases": len(evalset.cases)}}

    # ---- 业务评分 ----

    @router.get("/business-reviews")
    def list_all_business_reviews():
        """全表评审行，供管理后台审阅。"""
        rows = reviews.list_all()
        return {"data": {"reviews": rows, "count": len(rows)}}

    # ---- 报表 ----

    @router.get("/reports/cost")
    def cost_report(day: str | None = Query(default=None)):
        try:
            snapshot = cost.to_dict_stats(day)
        except AttributeError:
            snapshot = {}
        return snapshot or {"note": "当日无记录"}

    @router.get("/reports/schedule")
    def schedule_report():
        schedule_path = project_root / "config" / "ingest_schedule.json"
        schedule = load_schedule(
            schedule_path if schedule_path.is_file() else None
        )
        return {"data": schedule_to_dict(schedule)}

    return router


__all__ = ["build_admin_router", "build_articles_router"]
