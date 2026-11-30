"""文案生成（Content Studio）运行路由。

从 integration 分支移植：POST /content/runs 触发统一工作流，
GET /content/status 查询可用性。生成结果自动入台账（文案库可见）。
"""

from __future__ import annotations

from importlib import import_module
import logging
from pathlib import Path
from types import ModuleType
import os
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from powercopy.copywriting.contracts import GenerationMode, Platform
from powercopy.core.llm import LLMClient
from powercopy.ledger import (
    BusinessReviewLedger, ContentLedger, KnowledgeCache, QualityLedger,
)
from powercopy.research.verification import PolicyCorpus
from powercopy.tools.builtin.policy_tools import build_live_registry
from workbench.runtime_api import database_path, live_configured


def resolve_workbench_rag_dir(project_root: Path) -> Path:
    import os

    return (project_root / (os.environ.get("POWERCOPY_INDEX_DIR") or "storage/rag")).resolve()


logger = logging.getLogger(__name__)
WORKFLOW_MODULE = "powercopy.workflows.content"
UNAVAILABLE = {"code": "CONTENT_WORKFLOW_UNAVAILABLE", "message": "统一内容工作流尚未接入当前后端。"}
DATA_UNAVAILABLE = {"code": "CONTENT_DATA_UNAVAILABLE", "message": "政策库或研究索引未就绪，无法启动创作。"}
LIVE_DISABLED = {"code": "LIVE_MODEL_DISABLED", "message": "真实模型需要服务端授权并确认本次调用。"}
RUN_FAILED = {"code": "CONTENT_RUN_FAILED", "message": "内容工作流执行失败，请查看本地服务日志。"}


class ContentRunRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)

    topic: str = Field(min_length=1, max_length=200)
    target_audience: str = Field(default="", max_length=100)
    region: str = Field(default="", max_length=40)
    platform: Literal["wechat_mp", "website", "linkedin", "general"] = "wechat_mp"
    target_chars: int = Field(default=800, ge=100, le=5_000)
    style: str = Field(default="专业、通俗、可信", max_length=200)
    purpose: str = Field(default="", max_length=500)
    mode: Literal["mock", "live"] = "mock"
    confirm_live: bool = False
    enable_review: bool = True
    enable_revision: bool = True
    max_revisions: int = Field(default=1, ge=0, le=3)
    max_api_attempts: int = Field(default=12, ge=1, le=20)
    max_known_tokens: int = Field(default=40_000, ge=1_000, le=100_000)
    max_questions: int = Field(default=5, ge=1, le=12)
    max_tool_calls: int = Field(default=8, ge=1, le=30)

    @model_validator(mode="after")
    def validate_revision(self):
        if self.enable_revision and not self.enable_review:
            raise ValueError("自动修订需要启用审核")
        if self.max_revisions > self.max_api_attempts:
            raise ValueError("自动修订次数不能超过 API 尝试次数")
        return self

    def service_payload(self) -> dict:
        values = self.model_dump(exclude={"confirm_live"})
        values["mode"] = GenerationMode(self.mode)
        values["platform"] = Platform(self.platform)
        return values


def _load_workflow() -> ModuleType | None:
    try:
        module = import_module(WORKFLOW_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name not in {"powercopy.workflows", WORKFLOW_MODULE}:
            raise
        return None
    required = ("ContentWorkflowRequest", "ContentWorkflowService")
    return module if all(callable(getattr(module, name, None)) for name in required) else None


def _data_ready(project_root: Path) -> bool:
    rag = resolve_workbench_rag_dir(project_root)
    manifest_ready = (rag / "chunks.json").is_file()
    search_index_ready = (rag / "lexical.db").is_file() and (rag / "dense.npz").is_file()
    return database_path(project_root).is_file() and manifest_ready and search_index_ready


def _execute_workflow(
    project_root: Path,
    request: ContentRunRequest,
    workflow: ModuleType,
    *,
    knowledge_cache=None,
):
    workflow_request = workflow.ContentWorkflowRequest(**request.service_payload())
    db_path = database_path(project_root)
    rag_dir = resolve_workbench_rag_dir(project_root)
    registry = build_live_registry(db_path, rag_dir=rag_dir)
    corpus = PolicyCorpus(db_path, rag_dir / "chunks.json")
    if request.mode == "mock":
        return workflow.ContentWorkflowService(corpus, registry).run(workflow_request)

    llm = LLMClient()
    try:
        service = workflow.ContentWorkflowService(
            corpus,
            registry,
            research_llm=llm,
            copywriting_llm=llm,
            reviewer_llm=llm,
            reviser_llm=llm,
            model_name=llm.model,
            knowledge_cache=knowledge_cache,
        )
        return service.run(workflow_request)
    finally:
        llm.client.close()


def _serialize_result(result) -> dict:
    research = result.research
    draft = result.draft
    review = result.review
    payload = result.model_dump(mode="json")
    if payload["mode"] == "live" and payload["research"]:
        research_data = payload["research"]
        if research_data["research_status"] == "failed":
            research_data["status_reason"] = "研究未能完成。"
        research_data["uncertainties"] = [
            "部分研究步骤未完成，请在服务端检查运行情况。"
        ] if research_data["uncertainties"] else []
        research_data["unanswered_questions"] = [
            question["text"] for question in research_data["research_questions"] if not question["answered"]
        ]
    return {
        "task_id": result.task_id,
        "status": payload["final_status"],
        "status_reason": payload["status_reason"],
        "generation_mode": payload["mode"],
        "evidence_package": payload["research"],
        "content_draft": payload["draft"],
        "research_statistics": research.statistics() if research is not None else None,
        "draft_statistics": draft.statistics() if draft is not None else None,
        "review_report": payload["review"],
        "review_statistics": review.statistics() if review is not None else None,
        "revision": payload["revision"],
        "revision_records": [payload["revision"]] if payload["revision"] else [],
        "budget": payload["budget_snapshot"],
        "stage_timings_ms": payload["stage_timings_ms"],
        "requires_human": result.requires_human(),
        "schema_version": payload["schema_version"],
    }


def build_content_runs_router(project_root: Path, storage_dir: Path) -> APIRouter:
    ledger = ContentLedger(storage_dir / "content.db")
    quality = QualityLedger(storage_dir / "quality.db")
    # 业务评分与生成质量共享同一 quality.db；各自持独立实例，只读聚合。
    reviews = BusinessReviewLedger(storage_dir / "quality.db")
    kcache = KnowledgeCache(storage_dir / "knowledge.db")
    router = APIRouter(prefix="/content", tags=["content-studio"])

    @router.get("/status")
    def status():
        workflow_available = _load_workflow() is not None
        data_available = _data_ready(project_root)
        available = workflow_available and data_available
        return {"data": {
            "workflow_available": workflow_available,
            "data_available": data_available,
            "mock_available": available,
            "live_available": available and live_configured(project_root),
            "review_available": available,
            "maximum_automatic_revisions": 3,
            "human_confirmation_available": False,
            "release_available": False,
        }}

    @router.get("/quality")
    def quality_summary(days: int = Query(default=7, ge=1, le=90)):
        """生成质量指标（最近 N 天）。"""
        return {"data": quality.summary(days=days)}

    @router.get("/knowledge-cache")
    def knowledge_cache_stats():
        """知识摘要缓存统计（ADR-011）。"""
        return {"data": kcache.stats()}

    @router.get("/quality/versions")
    def quality_versions():
        """按版本分组的指标（ADR-013），用于看新旧版本差异。"""
        return {"data": quality.version_stats()}

    @router.get("/quality/compare")
    def quality_compare(a: str = Query(...), b: str = Query(...)):
        """对比两个 config_hash 的指标（ADR-013），含业务评分聚合。"""
        return {"data": quality.compare(a, b, reviews=reviews)}

    @router.post("/runs")
    def run(request: ContentRunRequest):
        if request.mode == "live" and (not request.confirm_live or not live_configured(project_root)):
            raise HTTPException(403, detail=LIVE_DISABLED)

        workflow = _load_workflow()
        if workflow is None:
            raise HTTPException(503, detail=UNAVAILABLE)
        if not _data_ready(project_root):
            raise HTTPException(503, detail=DATA_UNAVAILABLE)

        try:
            result = _execute_workflow(
                project_root, request, workflow, knowledge_cache=kcache
            )
            payload = _serialize_result(result)
        except Exception as error:
            logger.warning("Content workflow execution failed (%s)", type(error).__name__)
            raise HTTPException(500, detail=RUN_FAILED) from None

        # ---- 入台账：生成结果进文案库，不丢 ----
        article_id = f"art-{result.task_id.removeprefix('task-')}"
        draft_payload = payload.get("content_draft") or {}
        research_payload = payload.get("evidence_package") or {}
        usage = draft_payload.get("token_usage") or {}
        body = draft_payload.get("body") or ""

        if body:
            ledger.create_article(
                article_id=article_id,
                topic=request.topic,
                title=draft_payload.get("title") or request.topic[:100],
                body=body,
                task_id=result.task_id,
                research_id=research_payload.get("research_id", ""),
                target_chars=request.target_chars,
                platform=str(draft_payload.get("platform") or request.platform),
                audience=request.target_audience,
                mode=payload["generation_mode"],
                model_name=draft_payload.get("model_name", ""),
                key_points=draft_payload.get("key_points") or [],
                evidence_refs=draft_payload.get("evidence_refs") or [],
                review_notes=draft_payload.get("review_notes") or [],
                version_id=f"ver-{result.task_id.removeprefix('task-')}1",
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
                total_tokens=usage.get("total_tokens"),
                auto_review=True,
                auto_reason=(
                    f"自动审核：{payload.get('review_report', {}).get('status', 'unknown')}"
                    if payload.get("review_report")
                    else "自动审核完成"
                ),
            )

        # ---- 生成质量指标（效果监控最小版）----
        rs = payload.get("research_statistics") or {}
        ds = payload.get("draft_statistics") or {}
        review_report = payload.get("review_report") or {}
        timing = payload.get("stage_timings_ms") or {}
        duration_ms = sum(
            int(v) for v in timing.values() if isinstance(v, (int, float))
        )
        # ADR-013：版本标识。把模型+提示词版本+关键配置算成哈希，
        # 让改提示词/换模型后的指标能自动分组对比。
        from powercopy.versioning import compute_config_hash, prompt_versions

        effective_model = draft_payload.get("model_name", "") or os.getenv(
            "LLM_MODEL", ""
        )
        config_hash = compute_config_hash(
            model=effective_model,
            max_revisions=int(request.max_revisions),
            target_chars=int(request.target_chars),
        )

        quality.record(
            request_id=result.task_id,
            article_id=article_id if body else "",
            model=effective_model,
            config_hash=config_hash,
            prompt_versions=prompt_versions(),
            mode=payload["generation_mode"],
            final_status=payload["status"],
            evidence_count=len(
                (payload.get("evidence_package") or {}).get("evidence_items", [])
            ) if isinstance(payload.get("evidence_package"), dict) else 0,
            claims_total=int(rs.get("claims_total") or 0),
            claims_verified=int(rs.get("claims_text_verified") or 0),
            points_total=int(ds.get("key_points_total") or 0),
            citations_ok=int(ds.get("key_points_bound_to_evidence") or 0),
            review_status=review_report.get("status", ""),
            revision_used=bool(payload.get("revision")),
            aborted=(payload["status"] == "aborted"),
            duration_ms=duration_ms,
            total_tokens=usage.get("total_tokens"),
        )

        payload["article_id"] = article_id if body else None
        return {"data": payload}

    return router


__all__ = ["ContentRunRequest", "build_content_runs_router"]
