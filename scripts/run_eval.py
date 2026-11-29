"""固定评测集执行器（ADR-014）。

用法
----
    # Mock 模式，快速验证评测框架（不花钱）
    python scripts/run_eval.py

    # 真实模型 + 指定 tag（花钱）
    POWERCOPY_ALLOW_LIVE=1 python scripts/run_eval.py --live --tag v2

    # 自定义测试集
    python scripts/run_eval.py --set config/eval_set.json --live --tag prompt-v3

    # 对比两个 tag
    python scripts/run_eval.py --compare ev-prompt-v1 ev-prompt-v2

评测结果写入 storage/quality.db（is_eval=1），与线上数据隔离。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import dotenv_values  # noqa: E402

from powercopy.eval.evalset import load_eval_set, evaluate_case  # noqa: E402
from powercopy.ledger import QualityLedger  # noqa: E402
from powercopy.research.verification import PolicyCorpus  # noqa: E402
from powercopy.tools.builtin.policy_tools import build_live_registry  # noqa: E402
from powercopy.versioning import compute_config_hash, prompt_versions  # noqa: E402
from powercopy.workflows import (  # noqa: E402
    ContentWorkflowRequest,
    ContentWorkflowService,
)

DEFAULT_SET = ROOT / "config" / "eval_set.json"
DEFAULT_DB = ROOT / "storage" / "policies_versioned.db"
DEFAULT_MANIFEST = ROOT / "storage" / "rag" / "chunks.json"
QUALITY_DB = ROOT / "storage" / "quality.db"


def _result_to_dict(result) -> dict:
    """把 WorkflowResult 转成 evaluate_case 需要的 dict。"""

    draft = result.draft
    research = result.research

    body = ""
    if draft is not None:
        body = getattr(draft, "body", "") or ""

    points_total = 0
    points_ok = 0
    if draft is not None:
        kps = getattr(draft, "key_points", []) or []
        points_total = len(kps)
        points_ok = sum(1 for kp in kps if getattr(kp, "evidence_ids", None))

    evidence_count = len(getattr(research, "evidence_items", []) or [])

    timing = getattr(result, "stage_timings_ms", {}) or {}

    return {
        "task_id": result.task_id,
        "status": str(result.final_status),
        "content_draft": {"body": body},
        "research_statistics": {"evidence_items_total": evidence_count},
        "draft_statistics": {
            "key_points_total": points_total,
            "key_points_bound_to_evidence": points_ok,
        },
        "stage_timings_ms": timing,
    }


def run_eval(args) -> int:
    evalset = load_eval_set(args.set)
    quality = QualityLedger(QUALITY_DB)

    settings = dotenv_values(ROOT / ".env")
    model_name = os.environ.get("LLM_MODEL") or settings.get("LLM_MODEL") or "mock"
    mode = "live" if args.live else "mock"

    print("=" * 72)
    print(f"固定评测集：{evalset.version}  用例数：{len(evalset.cases)}")
    print(f"模式：{mode}  模型：{model_name}  tag：{args.tag or '(无)'}")
    print("=" * 72)

    # 构建服务
    registry = build_live_registry(DEFAULT_DB)
    corpus = PolicyCorpus(DEFAULT_DB, DEFAULT_MANIFEST)
    service_kwargs = {"model_name": model_name}

    if args.live:
        if os.environ.get("POWERCOPY_ALLOW_LIVE") != "1":
            print("错误：真实模式需设置 POWERCOPY_ALLOW_LIVE=1", file=sys.stderr)
            return 2
        from powercopy.core.llm import LLMClient

        shared = LLMClient()
        service_kwargs.update(
            research_llm=shared, copywriting_llm=shared,
            reviewer_llm=shared, reviser_llm=shared,
        )
        print("⚠ 真实模型模式，将产生 API 费用\n")

    service = ContentWorkflowService(corpus, registry, **service_kwargs)

    config_hash = compute_config_hash(
        model=model_name,
        max_revisions=1,
        target_chars=800,
    )
    eval_tag = args.tag or config_hash

    outcomes = []
    for case in evalset.cases:
        print(f"\n[{case.id}] {case.topic[:44]}")
        t0 = time.time()
        request = ContentWorkflowRequest(
            topic=case.topic,
            target_audience=case.target_audience,
            region=case.region,
            purpose=case.purpose,
            platform="wechat_mp",
            target_chars=800,
            mode=mode,
            max_questions=2,
            max_tool_calls=3,
            max_api_attempts=20,
            max_known_tokens=60000,
        )
        try:
            result = service.run(request)
            d = _result_to_dict(result)
        except Exception as exc:
            print(f"  执行异常：{type(exc).__name__}: {exc}")
            d = {
                "task_id": "error", "status": "failed",
                "content_draft": {"body": ""},
                "research_statistics": {"evidence_items_total": 0},
                "draft_statistics": {
                    "key_points_total": 0, "key_points_bound_to_evidence": 0
                },
                "stage_timings_ms": {},
            }

        verdict = evaluate_case(case, evalset.default_criteria, d)
        outcomes.append(verdict)

        elapsed = time.time() - t0
        mark = "✅" if verdict["passed"] else "❌"
        print(f"  {mark} {elapsed:.0f}s | 状态={verdict['status']}")
        failed = [k for k, v in verdict["checks"].items() if not v]
        if failed:
            print(f"     未通过项：{', '.join(failed)}")
            print(f"     详情：{verdict['details']}")

        # 写入质量库（is_eval=1，与线上隔离）
        timing = d.get("stage_timings_ms") or {}
        quality.record(
            request_id=f"eval-{eval_tag}-{case.id}-{int(t0)}",
            article_id=case.id,
            model=model_name,
            mode=mode,
            final_status=verdict["status"],
            evidence_count=verdict["details"].get("evidence_count", 0),
            claims_verified=0,
            points_total=d["draft_statistics"]["key_points_total"],
            citations_ok=d["draft_statistics"]["key_points_bound_to_evidence"],
            review_status="",
            aborted=(verdict["status"] == "aborted"),
            duration_ms=sum(
                int(v) for v in timing.values() if isinstance(v, (int, float))
            ),
            config_hash=f"eval-{eval_tag}",
            prompt_versions=prompt_versions(),
            is_eval=True,
        )

    # 汇总
    passed = sum(1 for o in outcomes if o["passed"])
    print("\n" + "=" * 72)
    print(f"评测结果：{passed}/{len(outcomes)} 通过  （tag: {eval_tag}）")
    print("=" * 72)

    # 保存明细
    out = ROOT / "storage" / "workflow" / f"eval-{eval_tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({
            "tag": eval_tag, "model": model_name, "mode": mode,
            "evalset_version": evalset.version,
            "passed": passed, "total": len(outcomes),
            "cases": outcomes,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"明细已保存：{out}")
    return 0 if passed == len(outcomes) else 1


def compare_tags(tag_a: str, tag_b: str) -> int:
    quality = QualityLedger(QUALITY_DB)
    result = quality.compare(f"eval-{tag_a}", f"eval-{tag_b}")
    print("=" * 72)
    print(f"评测对比：{tag_a}  vs  {tag_b}")
    print("=" * 72)
    for label in ("a", "b"):
        v = result[label]
        print(f"  {label.upper()}: {v['runs']} 次 | "
              f"引用通过率={v['citation_pass_rate']} | "
              f"耗时={v['avg_duration_ms']}ms | token={v['avg_tokens']}")
    print("\n差异（B - A）：")
    for k, v in result["delta"].items():
        print(f"  {k}: {v}")
    print(f"\n{result['note']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="固定评测集执行器")
    parser.add_argument("--set", type=Path, default=DEFAULT_SET, help="评测集 JSON 路径")
    parser.add_argument("--live", action="store_true", help="真实模型模式（花钱）")
    parser.add_argument("--tag", default="", help="本次评测的版本标签")
    parser.add_argument("--compare", nargs=2, metavar=("A", "B"),
                        help="对比两个评测 tag，不执行生成")
    args = parser.parse_args()

    if args.compare:
        return compare_tags(*args.compare)
    return run_eval(args)


if __name__ == "__main__":
    raise SystemExit(main())
