"""业务评分台账专项测试（Task 1）。"""

from __future__ import annotations

from powercopy.ledger.business_review import (
    BusinessReviewLedger, BusinessReviewRequest, weighted,
)


def _req(**kw):
    base = dict(reviewer="张三", fact_score=4, evidence_score=5,
                readability_score=3, veto=False, veto_reason="", note="")
    base.update(kw)
    return BusinessReviewRequest(**base)


def test_weighted():
    assert weighted(4, 5, 3) == 3.9   # 1.2 + 1.5 + 1.2


def test_submit_and_get(tmp_path):
    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("art-1", _req(), config_hash="abc123")
    rows = led.get("art-1")
    assert len(rows) == 1
    assert rows[0]["weighted_score"] == 3.9
    assert rows[0]["config_hash"] == "abc123"


def test_upsert_updates_not_duplicates(tmp_path):
    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("art-1", _req(), config_hash="abc123")
    led.submit("art-1", _req(fact_score=2, readability_score=2), config_hash="abc123")
    rows = led.get("art-1")
    assert len(rows) == 1
    assert rows[0]["weighted_score"] == 2.9   # 0.6 + 1.5 + 0.8


def test_different_reviewers_are_separate_rows(tmp_path):
    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("art-1", _req(reviewer="张三"), config_hash=None)
    led.submit("art-1", _req(reviewer="李四"), config_hash=None)
    assert len(led.get("art-1")) == 2


def test_scores_out_of_range_rejected():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _req(fact_score=6)
    with pytest.raises(ValidationError):
        _req(fact_score=0)
    with pytest.raises(ValidationError):
        _req(evidence_score=6)
    with pytest.raises(ValidationError):
        _req(readability_score=0)


def test_null_config_hash_allowed(tmp_path):
    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("art-old", _req(), config_hash=None)
    assert led.get("art-old")[0]["config_hash"] is None


def test_score_for_hash(tmp_path):
    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("art-1", _req(), config_hash="abc123")
    led.submit("art-2", _req(fact_score=5, evidence_score=5, readability_score=5), config_hash="abc123")
    led.submit("art-3", _req(fact_score=1, evidence_score=1, readability_score=1, veto=True), config_hash="abc123")
    s = led.score_for_hash("abc123")
    assert s["count"] == 2          # 否决的排除
    assert s["avg_score"] == 4.45   # (3.9 + 5.0) / 2
    assert s["veto_count"] == 1


def test_list_all(tmp_path):
    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("art-1", _req(), config_hash="abc123")
    led.submit("art-2", _req(), config_hash=None)
    assert len(led.list_all()) == 2


def test_vetoed_review_excluded_from_average(tmp_path):
    """否决行不计入 avg，A 版只有 1 份有效评分，B 版无评分。"""
    from powercopy.ledger.quality_ledger import QualityLedger

    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("a1", _req(), config_hash="h1")                 # 3.9
    led.submit("a2", _req(veto=True, fact_score=1, evidence_score=1,
                          readability_score=1), config_hash="h1")  # 排除
    q = QualityLedger(tmp_path / "q.db")
    q.record(request_id="r1", config_hash="h1", points_total=10, citations_ok=10)
    out = q.compare("h1", "h2", reviews=led)
    assert out["a"]["business_score"] == 3.9
    assert out["a"]["business_review_count"] == 1
    assert out["b"]["business_score"] is None
    assert out["b"]["business_review_count"] == 0
    assert out["delta"]["business_score"] is None


def test_business_score_delta(tmp_path):
    from powercopy.ledger.quality_ledger import QualityLedger

    led = BusinessReviewLedger(tmp_path / "q.db")
    led.submit("a1", _req(), config_hash="h1")                       # 3.9
    led.submit("b1", _req(fact_score=5, evidence_score=5,
                          readability_score=5), config_hash="h2")    # 5.0
    q = QualityLedger(tmp_path / "q.db")
    out = q.compare("h1", "h2", reviews=led)
    assert out["delta"]["business_score"] == 1.1


def test_compare_without_reviews_keeps_none(tmp_path):
    """不传 reviews 时行为不变，business_score 为 None（向后兼容）。"""
    from powercopy.ledger.quality_ledger import QualityLedger

    q = QualityLedger(tmp_path / "q.db")
    q.record(request_id="r1", config_hash="h1", points_total=10, citations_ok=10)
    out = q.compare("h1", "h2")
    assert out["a"]["business_score"] is None
    assert out["a"]["business_review_count"] == 0
    assert out["delta"]["business_score"] is None
