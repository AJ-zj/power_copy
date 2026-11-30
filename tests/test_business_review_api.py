"""业务评分 API 端点专项测试（Task 2）。

隔离原则：自行用 `FastAPI()` + `tmp_path` 拼装两个 router，
**禁止** `from workbench.main import app` —— 那会写真实 `storage/quality.db`，
测试之间互相污染，重跑还会撞 UNIQUE 约束。
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from workbench.content_api import build_admin_router, build_articles_router

PREFIX = "/api/workbench"


@pytest.fixture()
def client(tmp_path):
    """独立临时库：绝不写真实 storage/quality.db。"""
    storage = tmp_path / "storage"
    app = FastAPI()
    app.include_router(build_articles_router(storage), prefix=PREFIX)
    app.include_router(build_admin_router(tmp_path, storage), prefix=PREFIX)
    return TestClient(app)


def test_submit_and_read(client):
    r = client.post(f"{PREFIX}/articles/art-1/business-review", json={
        "reviewer": "张三", "fact_score": 4, "evidence_score": 5,
        "readability_score": 3, "veto": False, "veto_reason": "", "note": "可用",
    })
    assert r.status_code == 200, r.text
    assert r.json()["data"]["weighted_score"] == 3.9
    g = client.get(f"{PREFIX}/articles/art-1/business-review")
    assert len(g.json()["data"]["reviews"]) == 1


def test_resubmit_updates_not_duplicates(client):
    """同一打分人重复提交是更新，列表仍只有 1 行。"""
    payload = {
        "reviewer": "张三", "fact_score": 4, "evidence_score": 4, "readability_score": 4,
    }
    client.post(f"{PREFIX}/articles/art-9/business-review", json=payload)
    payload["fact_score"] = 5
    r = client.post(f"{PREFIX}/articles/art-9/business-review", json=payload)
    assert r.status_code == 200
    g = client.get(f"{PREFIX}/articles/art-9/business-review")
    reviews = g.json()["data"]["reviews"]
    assert len(reviews) == 1
    assert reviews[0]["fact_score"] == 5


def test_invalid_score_returns_422(client):
    r = client.post(f"{PREFIX}/articles/art-1/business-review", json={
        "reviewer": "张三", "fact_score": 9, "evidence_score": 5, "readability_score": 3,
    })
    assert r.status_code == 422


def test_extra_field_rejected(client):
    r = client.post(f"{PREFIX}/articles/art-1/business-review", json={
        "reviewer": "张三", "fact_score": 4, "evidence_score": 5,
        "readability_score": 3, "unexpected": 1,
    })
    assert r.status_code == 422


def test_admin_list(client):
    client.post(f"{PREFIX}/articles/art-2/business-review", json={
        "reviewer": "李四", "fact_score": 5, "evidence_score": 5, "readability_score": 5,
    })
    r = client.get(f"{PREFIX}/admin/business-reviews")
    assert r.status_code == 200
    assert r.json()["data"]["count"] >= 1


def test_config_hash_resolution_ignores_eval_rows(tmp_path):
    """eval 行与非空哈希都候选时，只取 is_eval=0 且 hash 非空的最新行。"""
    from powercopy.ledger.quality_ledger import QualityLedger

    from workbench.content_api import _resolve_config_hash

    db = tmp_path / "q.db"
    q = QualityLedger(db)
    q.record(request_id="r-old", article_id="art-x", config_hash="hash-old", is_eval=0)
    q.record(request_id="r-eval", article_id="art-x", config_hash="hash-eval", is_eval=1)
    q.record(request_id="r-new", article_id="art-x", config_hash="hash-new", is_eval=0)
    assert _resolve_config_hash(db, "art-x") == "hash-new"


def test_config_hash_resolution_skips_empty_hash(tmp_path):
    """最新行 hash 为空时，回退到更早的非空行；全空返回 None。"""
    from powercopy.ledger.quality_ledger import QualityLedger

    from workbench.content_api import _resolve_config_hash

    db = tmp_path / "q.db"
    q = QualityLedger(db)
    q.record(request_id="r1", article_id="art-x", config_hash="hash-real", is_eval=0)
    q.record(request_id="r2", article_id="art-x", config_hash="", is_eval=0)
    assert _resolve_config_hash(db, "art-x") == "hash-real"
    assert _resolve_config_hash(db, "art-none") is None


def test_missing_db_returns_none(tmp_path):
    """quality.db 还不存在时不能炸，直接返回 None。"""
    from workbench.content_api import _resolve_config_hash

    assert _resolve_config_hash(tmp_path / "absent.db", "art-x") is None


def test_locked_db_raises_instead_of_silent_none(tmp_path):
    """库被锁必须原样抛错，不能静默存成 NULL（失败关闭）。"""
    import sqlite3

    import pytest

    from workbench.content_api import _resolve_config_hash
    from powercopy.ledger.quality_ledger import QualityLedger

    db = tmp_path / "q.db"
    q = QualityLedger(db)
    q.record(request_id="r1", article_id="art-x", config_hash="hash-real")
    blocker = sqlite3.connect(db)
    try:
        blocker.execute("BEGIN EXCLUSIVE")
        with pytest.raises(sqlite3.OperationalError):
            _resolve_config_hash(db, "art-x")
    finally:
        blocker.rollback()
        blocker.close()


def test_null_config_hash_allowed(client):
    """老文章无哈希时 submit 仍成功，config_hash 为 null。"""
    r = client.post(f"{PREFIX}/articles/art-no-hash/business-review", json={
        "reviewer": "王五", "fact_score": 3, "evidence_score": 3, "readability_score": 3,
    })
    assert r.status_code == 200
    assert r.json()["data"]["config_hash"] is None
