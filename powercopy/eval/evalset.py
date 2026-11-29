"""固定评测集与自定义成功标准（ADR-014）。

设计原则：
- 测试集用 JSON 配置，用户可自定义题目
- 成功标准用 JSON 配置，用户可自定义阈值
- 判定只基于客观可测字段，不用 LLM 评委（避免不稳定）
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EvalCriteria(BaseModel):
    """成功标准：全部基于客观可测字段。"""

    model_config = ConfigDict(extra="forbid")

    must_not_abort: bool = True
    """不能因证据不足中止。"""

    min_citation_pass_rate: float = Field(default=0.9, ge=0, le=1)
    """引用校验通过率下限（citations_ok / points_total）。"""

    min_evidence_count: int = Field(default=3, ge=0)
    """最少召回证据数。"""

    expect_keywords_all: bool = True
    """expect_keywords 是否必须全部出现在正文（字面匹配）。"""

    max_duration_ms: int = Field(default=600_000, ge=0)
    """耗时上限（毫秒）。"""


class EvalCase(BaseModel):
    """一个评测用例。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    topic: str = Field(min_length=1, max_length=500)
    target_audience: str = Field(default="工商业用电企业", max_length=100)
    region: str = Field(default="", max_length=50)
    purpose: str = Field(default="政策科普", max_length=300)
    expect_keywords: list[str] = Field(default_factory=list)
    expect_min_chars: int = Field(default=0, ge=0)
    criteria: EvalCriteria | None = None
    """用例可覆盖全局标准。"""
    note: str = Field(default="", max_length=300)


class EvalSet(BaseModel):
    """评测集。"""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(default="evalset-v1", max_length=50)
    default_criteria: EvalCriteria = Field(default_factory=EvalCriteria)
    cases: list[EvalCase] = Field(min_length=1)

    @field_validator("cases")
    @classmethod
    def _unique_ids(cls, cases: list[EvalCase]) -> list[EvalCase]:
        ids = [c.id for c in cases]
        if len(ids) != len(set(ids)):
            raise ValueError("评测用例 id 必须唯一")
        return cases


def load_eval_set(path: str | Path) -> EvalSet:
    """从 JSON 加载并校验评测集。"""

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"评测集文件不存在: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"评测集 JSON 解析失败: {exc}") from exc
    return EvalSet.model_validate(data)


def evaluate_case(
    case: EvalCase,
    default: EvalCriteria,
    result: dict[str, Any],
) -> dict:
    """按成功标准判定一个用例是否通过。

    result 是 _serialize_result 的输出（含 statistics）。
    """

    criteria = case.criteria or default
    rs = result.get("research_statistics") or {}
    ds = result.get("draft_statistics") or {}
    body = (result.get("content_draft") or {}).get("body") or ""
    timing = result.get("stage_timings_ms") or {}
    duration_ms = sum(
        int(v) for v in timing.values() if isinstance(v, (int, float))
    )

    points = int(ds.get("key_points_total") or 0)
    ok = int(ds.get("key_points_bound_to_evidence") or 0)
    citation_rate = (ok / points) if points else None
    evidence_count = int(rs.get("evidence_items_total") or 0)
    aborted = result.get("status") == "aborted"

    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}

    # 1. 不能中止
    checks["not_aborted"] = (not aborted) if criteria.must_not_abort else True
    details["status"] = result.get("status")

    # 2. 引用通过率
    # 注意：当标准为 0（如"无资料拒答"反例）时，没有要点也应判通过——
    # 反例的期望就是"不产出文案"，此时 citation_rate=None 是正确行为。
    if criteria.min_citation_pass_rate <= 0:
        checks["citation_rate"] = True
    else:
        checks["citation_rate"] = (
            citation_rate is not None
            and citation_rate >= criteria.min_citation_pass_rate
        )
    details["citation_pass_rate"] = citation_rate
    details["min_required"] = criteria.min_citation_pass_rate

    # 3. 证据数
    checks["evidence_count"] = evidence_count >= criteria.min_evidence_count
    details["evidence_count"] = evidence_count

    # 4. 关键词（字面匹配）
    if case.expect_keywords and criteria.expect_keywords_all:
        missing = [kw for kw in case.expect_keywords if kw not in body]
        checks["keywords"] = not missing
        details["missing_keywords"] = missing
    else:
        checks["keywords"] = True
        details["missing_keywords"] = []

    # 5. 字数（用例自定义下限）
    if case.expect_min_chars:
        checks["min_chars"] = len(body) >= case.expect_min_chars
        details["char_count"] = len(body)
    else:
        checks["min_chars"] = True
        details["char_count"] = len(body)

    # 6. 耗时
    checks["duration"] = duration_ms <= criteria.max_duration_ms
    details["duration_ms"] = duration_ms

    passed = all(checks.values())
    return {
        "case_id": case.id,
        "passed": passed,
        "checks": checks,
        "details": details,
        "task_id": result.get("task_id"),
        "status": result.get("status"),
    }


__all__ = [
    "EvalCriteria", "EvalCase", "EvalSet",
    "load_eval_set", "evaluate_case",
]
