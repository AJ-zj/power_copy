# 业务评分回填 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让业务人员在系统里给文案打 3 维度分 + 否决项，分数结构化存储、绑定版本，并在版本对比页显示业务评分。

**Architecture:** 独立模块 `powercopy/ledger/business_review.py` 管理新表 `business_reviews`（存 `quality.db`，与生成指标同库，便于用 `article_id` 解析 `config_hash`）。文章路由增删 3 个端点；`QualityLedger.compare()` 扩一行聚合业务评分；前端 `ContentLibrary` 加打分面板、`AdminConsole` 版本对比表加一行。

**Tech Stack:** Python 3.12 / SQLite / FastAPI / Pydantic V2 / React 19 + Vite / TypeScript strict。测试用 `pytest` + 真实临时 SQLite（`AGENTS.md` 约定）。

**Spec:** `docs/superpowers/specs/2026-11-30-business-review-scoring-design.md`

## Global Constraints

- 依赖克制：只用标准库 `sqlite3` + 已有 `pydantic`，不引新第三方包。
- 显式编码：所有文件读写必须 `encoding="utf-8"`。
- 分数取值：三个维度均为 1-5 整数；`weighted_score = fact*0.3 + evidence*0.3 + readability*0.4`。
- 否决项 `veto` 命中即不合格，不能被加权分掩盖。
- `config_hash` 可空：老文章没有版本哈希是事实，不造假、不补造。
- 不改 `review_logs`（人工审核动作 ≠ 业务质量评分），不改 `articles` 表结构。
- 重复提交：同一 `(article_id, reviewer)` 更新，不重复插入。
- API 响应统一包 `{"data": ...}`（前端 `client.ts` 约定）。
- 提交前全量回归通过；测试数字取实际执行结果。

## Review Focus

1. **分数越界**：`fact_score=6` 或 `0` 应被 Pydantic 拒绝（FastAPI 统一返回 422），不进库 → Task 1 的 `test_scores_out_of_range_rejected`。
2. **`config_hash` 为空的老文章**：可打分、可读取，但 `version_stats` 不把它算进任何版本 → Task 2 的 `test_null_config_hash_allowed`。
3. **版本哈希解析**：`article_id` 在 `generation_metrics` 里对应多条记录（含 `is_eval=1`）时，只取 `is_eval=0 AND config_hash != ''` 的那条 → Task 2 的 `test_config_hash_resolution_ignores_eval_rows`。
4. **否决项与加权分冲突**：`veto=True` 时即使三个 5 分，`compare()` 聚合也应能把该评分排除或标记 → Task 3 的 `test_vetoed_review_excluded_from_average`。
5. **重复打分**：第二次提交同一 `(article_id, reviewer)` 应覆盖第一次，`weighted_score` 重算 → Task 1 的 `test_upsert_updates_not_duplicates`。

---

## File Structure

| 文件 | 职责 |
|---|---|
| `powercopy/ledger/business_review.py` | 新建：`BusinessReviewLedger` 类 + `BusinessReviewRequest` Pydantic 模型 + 表 DDL |
| `powercopy/ledger/__init__.py` | 修改：导出新类 |
| `workbench/content_api.py` | 修改：`build_articles_router` 内加 3 个端点；`build_admin_router` 内加 1 个列表端点 |
| `powercopy/ledger/quality_ledger.py` | 修改：`compare()` 返回值增加 `business_score` 聚合 |
| `workbench/content_runs_api.py` | 修改：注入 `BusinessReviewLedger` 并传给 `quality.compare(a, b, reviews=reviews)` |
| `frontend/src/pages/content/ContentLibrary.tsx` | 修改：详情区加「业务评分」表单 |
| `frontend/src/pages/content/AdminConsole.tsx` | 修改：版本对比结果表加「业务评分」一行 |
| `tests/test_business_review.py` | 新建：数据层 + 聚合测试 |
| `tests/test_business_review_api.py` | 新建：FastAPI 端点测试 |

---

### Task 1: 数据层 `BusinessReviewLedger`

**Files:**
- Create: `powercopy/ledger/business_review.py`
- Modify: `powercopy/ledger/__init__.py`
- Test: `tests/test_business_review.py`

**Interfaces:**
- Consumes: `sqlite3`, `pydantic.BaseModel/Field`, `datetime`, `pathlib.Path`
- Produces:
  - `class BusinessReviewRequest(BaseModel)` — 字段：`reviewer: str`, `fact_score: int(ge=1,le=5)`, `evidence_score: int(ge=1,le=5)`, `readability_score: int(ge=1,le=5)`, `veto: bool = False`, `veto_reason: str = ""`, `note: str = ""`；`model_config = ConfigDict(extra="forbid")`
  - `class BusinessReviewLedger` — `__init__(db_path)`, `submit(article_id: str, req: BusinessReviewRequest, config_hash: str | None) -> dict`, `get(article_id: str) -> list[dict]`, `list_all() -> list[dict]`, `score_for_hash(config_hash: str) -> dict`
  - `weighted(fact: int, evidence: int, readability: int) -> float`（模块级函数，`fact*0.3 + evidence*0.3 + readability*0.4`，`round(...,2)`）

- [ ] **Step 1: 写失败测试** `tests/test_business_review.py`

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_business_review.py -q`
Expected: FAIL — `ModuleNotFoundError: powercopy.ledger.business_review`

- [ ] **Step 3: 实现 `powercopy/ledger/business_review.py`**

表 `business_reviews`：`review_id INTEGER PRIMARY KEY AUTOINCREMENT`, `article_id TEXT NOT NULL`, `config_hash TEXT`, `reviewer TEXT NOT NULL`, `fact_score INTEGER NOT NULL`, `evidence_score INTEGER NOT NULL`, `readability_score INTEGER NOT NULL`, `weighted_score REAL NOT NULL`, `veto INTEGER NOT NULL DEFAULT 0`, `veto_reason TEXT NOT NULL DEFAULT ''`, `note TEXT NOT NULL DEFAULT ''`, `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`；`UNIQUE(article_id, reviewer)`；`CREATE INDEX IF NOT EXISTS idx_br_hash ON business_reviews(config_hash)`。

`submit` 用 `INSERT ... ON CONFLICT(article_id, reviewer) DO UPDATE SET ...`，`weighted_score` 由 `weighted()` 算。`score_for_hash` 只统计 `veto=0` 的行，返回 `{"count": int, "avg_score": float|None, "veto_count": int}`。DDL 用 `CREATE TABLE IF NOT EXISTS` 并写 `schema_meta` 版本行 `business-review-v1`（与既有 ledger 模式一致）。

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_business_review.py -q`
Expected: 8 passed

- [ ] **Step 5: 导出**

`powercopy/ledger/__init__.py` 追加 `from powercopy.ledger.business_review import BusinessReviewLedger, BusinessReviewRequest` 并加入 `__all__`。再跑一次 `pytest tests/test_business_review.py -q` 确认 8 passed。

- [ ] **Step 6: Commit**

```bash
git add powercopy/ledger/business_review.py powercopy/ledger/__init__.py tests/test_business_review.py
git commit -m "feat(ledger): 业务评分数据表 BusinessReviewLedger，含加权分/否决项/幂等提交"
```

---

### Task 2: API 端点

**Files:**
- Modify: `workbench/content_api.py`
- Test: `tests/test_business_review_api.py`

**Interfaces:**
- Consumes: Task 1 的 `BusinessReviewLedger`, `BusinessReviewRequest`；现有 `build_articles_router(storage_dir)` 与 `build_admin_router(project_root, storage_dir)`；`fastapi.testclient.TestClient`；`workbench.main.app`
- Produces:
  - `POST /api/workbench/articles/{article_id}/business-review` → `{"data": <row dict>}`
  - `GET /api/workbench/articles/{article_id}/business-review` → `{"data": {"reviews": [...]}}`
  - `GET /api/workbench/admin/business-reviews` → `{"data": {"reviews": [...], "count": int}}`
  - 内部辅助 `_resolve_config_hash(db_path: Path, article_id: str) -> str | None`：查 `generation_metrics`，条件 `article_id=? AND is_eval=0 AND config_hash != ''`，`ORDER BY id DESC LIMIT 1`，无结果返回 `None`（直接收 `db_path` 便于用临时库单测）

**关键点**：`build_articles_router` 和 `build_admin_router` 各需一个 `BusinessReviewLedger(storage_dir / "quality.db")` 实例——两个函数各自创建，不共享。

**测试隔离**：测试用独立 `FastAPI()` + `tmp_path` 拼装两个 router，**不能** `from workbench.main import app`——那会把 `PROJECT/storage/quality.db` 真实开发库写脏，测试之间互相污染，重复跑还会因为 UNIQUE 冲突变脸。

- [ ] **Step 1: 写失败测试** `tests/test_business_review_api.py`

```python
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from workbench.content_api import build_admin_router, build_articles_router

PREFIX = "/api/workbench"


@pytest.fixture()
def client(tmp_path):
    """独立临时库：绝不写真实 storage/quality.db。

    goal: 测试之间互不依赖、可重复跑、不污染开发数据。
    """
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


def test_null_config_hash_allowed(client):
    """老文章无哈希时 submit 仍成功，config_hash 为 null。"""
    r = client.post(f"{PREFIX}/articles/art-no-hash/business-review", json={
        "reviewer": "王五", "fact_score": 3, "evidence_score": 3, "readability_score": 3,
    })
    assert r.status_code == 200
    assert r.json()["data"]["config_hash"] is None
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_business_review_api.py -q`
Expected: FAIL —— `ImportError: cannot import name '_resolve_config_hash'`（函数还没写）；两个 router 端点相关断言 404。

- [ ] **Step 3: 实现端点**

在 `workbench/content_api.py` 顶部 import 追加 `BusinessReviewLedger, BusinessReviewRequest`。

`build_articles_router` 内 `ledger = ContentLedger(...)` 后加 `reviews = BusinessReviewLedger(storage_dir / "quality.db")`。加模块级辅助函数 `_resolve_config_hash(db_path: Path, article_id: str) -> str | None`（放在两个 router builder 之前，直接打开传入的 db 路径）：

```python
def _resolve_config_hash(db_path: Path, article_id: str) -> str | None:
    """按 article_id 找最近一次非 eval 且有哈希的生成记录。

    - 只读打开，库不存在直接返回 None（老库/新环境不能炸）。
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
    finally:
        conn.close()
    return row[0] if row else None
```

三个端点：
- `POST /{article_id}/business-review`：入参 `BusinessReviewRequest`，调 `_resolve_config_hash(storage_dir / "quality.db", article_id)`，再 `reviews.submit(article_id, payload, config_hash)`，返回 `{"data": <row>}`。**不校验文章是否存在**——评审包里的文章可能是评测/历史数据，业务方要对它打分，卡 404 会挡掉真实需求；`article_id` 由调用方保证。
- `GET /{article_id}/business-review`：`{"data": {"reviews": reviews.get(article_id)}}`
- `GET /admin/business-reviews`（在 `build_admin_router` 内，靠近 `/reports` 之前）：`{"data": {"reviews": reviews.list_all(), "count": len(reviews.list_all())}}`。同样在 `build_admin_router` 里加 `reviews = BusinessReviewLedger(storage_dir / "quality.db")`。

注意路由顺序：`/{article_id}/business-review`（两段）必须在 `/{article_id}`（一段）**之前**注册，否则 FastAPI 会先匹配到 `get_article`。现有 `get_article` 在 L92，新增端点插到 L92 之前。

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_business_review_api.py -q`
Expected: 9 passed（submit_and_read / resubmit_updates_not_duplicates / invalid_score_422 / extra_field_rejected / admin_list / hash_ignores_eval / hash_skips_empty / missing_db_none / null_hash_allowed）

- [ ] **Step 5: 确认没破坏既有端点**

Run: `pytest tests -q -k 'articles or admin or content_api'`
Expected: 全绿（结合当时基线数字判断）

另外跑一次全量，确认 Task 1 的 8 条仍然通过：
Run: `pytest tests/test_business_review.py -q`
Expected: 8 passed

- [ ] **Step 6: Commit**

```bash
git add workbench/content_api.py tests/test_business_review_api.py
git commit -m "feat(api): 业务评分提交/查询/列表端点，含 config_hash 解析"
```

---

### Task 3: 版本对比聚合业务评分

**Files:**
- Modify: `powercopy/ledger/quality_ledger.py`
- Modify: `workbench/content_runs_api.py`（仅在 `build_content_runs_router` 里把 `reviews` 传给 `quality.compare()`，若 `compare()` 改为接受可选参数）
- Test: `tests/test_business_review.py`（追加）

**Interfaces:**
- Consumes: Task 1 的 `BusinessReviewLedger.score_for_hash(config_hash) -> dict`
- Produces: `QualityLedger.compare(a, b, *, reviews: BusinessReviewLedger | None = None) -> dict`；返回值 `a` / `b` 各增 `business_score: float | None` 和 `business_review_count: int`，`delta` 增 `business_score: float | None`

**设计取舍**：`compare()` 用可选 `reviews` 参数而非内部直接打开 `BusinessReviewLedger`——保持 `QualityLedger` 对业务评分模块零依赖；由 `quality_compare` 端点注入。

- [ ] **Step 1: 写失败测试**（追加到 `tests/test_business_review.py`）

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `pytest tests/test_business_review.py -q -k 'vetoed or business_score_delta or without_reviews'`
Expected: FAIL — `TypeError: compare() got an unexpected keyword argument 'reviews'`（第三条 `without_reviews` 会因 KeyError 失败）

- [ ] **Step 3: 实现**

`quality_ledger.py` 的 `compare(self, config_hash_a, config_hash_b, *, reviews=None)`：在 `stats()` 闭包后，对 a/b 各取 `s = reviews.score_for_hash(hash) if reviews else {"count":0,"avg_score":None,"veto_count":0}`，把 `business_score = s["avg_score"]`、`business_review_count = s["count"]` 加进 a/b；`delta` 用现有 `delta()` 闭包对 `"business_score"` 再算一次。

`content_runs_api.py` 的 `build_content_runs_router` 里 `quality = QualityLedger(...)` 后加 `reviews = BusinessReviewLedger(storage_dir / "quality.db")`，并把 `quality_compare` 改为 `quality.compare(a, b, reviews=reviews)`；顶部 import 加 `BusinessReviewLedger`。

**注意**：`scripts/run_eval.py` 也调 `quality.compare(...)`，但它对比的是评测 tag，业务评分与之无关——保持不传 `reviews`，不要改它。

- [ ] **Step 4: 运行确认通过**

Run: `pytest tests/test_business_review.py tests/test_version_tagging.py -q`
Expected: 全绿（11 + 4 条）

- [ ] **Step 5: Commit**

```bash
git add powercopy/ledger/quality_ledger.py workbench/content_runs_api.py tests/test_business_review.py
git commit -m "feat(quality): 版本对比增加业务评分聚合，否决评分不纳入平均"
```

---

### Task 4: 前端打分表单

**Files:**
- Modify: `frontend/src/pages/content/ContentLibrary.tsx`
- Modify: `frontend/src/pages/content/content.css`
- Test: Playwright 手工验证（无 TS 单测框架）

**Interfaces:**
- Consumes: `get`, `post` from `../../api/client`；`Panel`, `Badge` from `../../components/ui`
- Produces: 文章详情区新增 `<Panel className="content-scoring">`；`BusinessReview` 类型与 `scoring` state；`submitScore()` 调 `POST /articles/{id}/business-review`

- [ ] **Step 1: 加类型与 state**

`ContentLibrary.tsx` 顶部加：

```typescript
interface BusinessReview {
  article_id: string; config_hash: string | null; reviewer: string
  fact_score: number; evidence_score: number; readability_score: number
  weighted_score: number; veto: number; veto_reason: string; note: string
  updated_at: string
}
interface ScoreForm {
  reviewer: string; fact_score: number; evidence_score: number
  readability_score: number; veto: boolean; veto_reason: string; note: string
}
```

组件内加 state：`scoring`（`BusinessReview | null`）、`scoreForm`（`ScoreForm`）、`scoreSaved`（string）。

**字段名必须是后端契约的 snake_case**（`fact_score` / `evidence_score` / `readability_score` / `veto_reason`）。后端 `BusinessReviewRequest` 是 `extra="forbid"`，写成 `vetoReason` 会直接 422 —— 这是本任务最容易踩的坑。

默认值：

```typescript
const emptyScoreForm = (): ScoreForm => ({
  reviewer: '业务人员', fact_score: 4, evidence_score: 4,
  readability_score: 4, veto: false, veto_reason: '', note: '',
})
```

- [ ] **Step 2: 加载已有评分**

`openArticle()` 里 `setSelected(data)` 之后追加：

```typescript
const scoreData = await get<{ reviews: BusinessReview[] }>(
  `/articles/${article.article_id}/business-review`,
)
const mine = scoreData.reviews?.[0] ?? null
setScoring(mine)
setScoreForm(mine
  ? { reviewer: mine.reviewer, fact_score: mine.fact_score,
      evidence_score: mine.evidence_score, readability_score: mine.readability_score,
      veto: mine.veto === 1, veto_reason: mine.veto_reason, note: mine.note }
  : emptyScoreForm())
setScoreSaved('')
```

切文章时 `setScoring(null)` + `setScoreForm(emptyScoreForm())` 先重置，避免上一篇的分数残留在下一篇。

- [ ] **Step 3: 加提交函数**

```typescript
const submitScore = async () => {
  if (!selected) return
  setBusy(true)
  try {
    await post<BusinessReview>(
      `/articles/${selected.article_id}/business-review`, scoreForm)
    const data = await get<{ reviews: BusinessReview[] }>(
      `/articles/${selected.article_id}/business-review`)
    setScoring(data.reviews?.[0] ?? null)
    setScoreSaved('已保存')
    window.setTimeout(() => setScoreSaved(''), 2500)
  } catch (e) { setError((e as Error).message) }
  finally { setBusy(false) }
}
```

- [ ] **Step 4: 渲染表单**

在 `content-actions` 那组按钮之后、`review_logs` 之前插入 `<Panel className="content-scoring">`：

- 标题行「业务评分」+ 已有评分时 `<Badge tone="accent">加权 {scoring.weighted_score}</Badge>` + 命中否决时 `<Badge tone="error">否决</Badge>`
- 三个维度各一行：标签 + 5 个 radio（`name` 分别 `fact`/`evidence`/`readability`，`value` 1..5，`checked={scoreForm.fact_score === n}`，`onChange` 写回 state）
- 否决项 checkbox（`scoreForm.veto`）+ 原因 input（`veto_reason`，`disabled={!scoreForm.veto}`）
- 打分人 input（`reviewer`，必填，空时禁用保存按钮）
- 备注 input（`note`）
- 保存按钮（`disabled={busy || !scoreForm.reviewer.trim()}`）+ `scoreSaved` 提示

所有 `onChange` 用 `setScoreForm(prev => ({ ...prev, xxx }))`，不要直接改对象。

- [ ] **Step 5: CSS**

`content.css` 加 `.content-scoring`、`.score-row`、`.score-options`、`.score-option` 的深色主题样式（参照现有 `.admin-metrics` / `#11262e` / `var(--accent, #4cc2d4)`）。radio 用 `accent-color` 适配深色背景，别用浏览器默认白底。

- [ ] **Step 6: TypeScript 检查**

Run: `pnpm exec tsc --noEmit`（在 `frontend/` 下，用 workspace 提供的 node/pnpm 路径）
Expected: exit 0

- [ ] **Step 7: Playwright 验证**

打开 `/#/content/library`，点开一篇文章，勾选分数、填打分人、点保存；刷新后确认评分仍在。检查 JS 零错误。并直连后端确认落库：

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/workbench/articles/<article_id>/business-review"
```

`weighted_score` 要与手算一致（如 4/5/3 → 3.9）。

- [ ] **Step 8: Commit**

```bash
git add frontend/src/pages/content/ContentLibrary.tsx frontend/src/pages/content/content.css
git commit -m "feat(ui): 文案库增加业务评分表单，在线打分并持久化"
```

---

### Task 5: 版本对比页显示业务评分

**Files:**
- Modify: `frontend/src/pages/content/AdminConsole.tsx`
- Modify: `frontend/src/pages/content/content.css`（如需）

**Interfaces:**
- Consumes: Task 3 扩展后的 `CompareData`（`a`/`b` 各增 `business_score`、`business_review_count`；`delta` 增 `business_score`）
- Produces: 版本对比结果表新增一行

- [ ] **Step 1: 扩展 `CompareData` 接口**

`a` / `b` 的匿名类型各加 `business_score: number | null; business_review_count: number`；`delta` 加 `business_score: number | null`。

- [ ] **Step 2: 表格加一行**

在版本对比结果表 `<tbody>` 末尾（「平均 token」行之后）加：

```tsx
<tr>
  <td>业务评分</td>
  <td>{compare.a.business_score ?? '—'}{compare.a.business_review_count > 0 && ` (${compare.a.business_review_count}份)`}</td>
  <td>{compare.b.business_score ?? '—'}{compare.b.business_review_count > 0 && ` (${compare.b.business_review_count}份)`}</td>
  <td>{compare.delta.business_score ?? '—'}</td>
</tr>
```

`@admin-hint` 文案补一句「业务评分来自文案库的人工打分，否决评分不计入平均」。

- [ ] **Step 3: TypeScript 检查**

Run: `pnpm exec tsc --noEmit`
Expected: exit 0

- [ ] **Step 4: Playwright 验证**

打开管理后台「版本对比」，点对比，确认表格出现「业务评分」行且 JS 零错误。

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/content/AdminConsole.tsx
git commit -m "feat(ui): 版本对比表增加业务评分行"
```

---

### Task 6: 全量回归与交付

**Files:**
- Create: `docs/adr/ADR-015-business-review-scoring.md`
- Modify: `docs/PROJECT_STATE.md`、`docs/CHANGELOG.md`（仅本模块相关段落；并行期间共享文档按 AGENTS.md 处理）

- [ ] **Step 1: 全量回归**

Run: `pytest tests -q --no-header -p no:cacheprovider`
Expected: 全绿（记录实际数字，写入提交信息）

- [ ] **Step 2: 写 ADR-015**

新增数据表 `business_reviews` 属「改变核心数据模型」，AGENTS.md 要求必须 ADR。至少覆盖：
- 背景：业务评审分只存在于 Word 评审包的勾选框里，机器读不到；改版后无法判断业务质量升降
- 备选方案（≥2，含「保持现状」）：A. 继续用 Word/Excel 勾选后手工转录；B. 系统内在线打分，存独立表；C. Excel 模板导入
- 决策：B。3 维度沿用评委包、`weighted_score` 固定权重、否决项独立存、`config_hash` 可空
- 后果：正面（结构化、可对比版本、可直接进评测体系）；负面/风险（评分主观、样本少、需要业务方愿意点几下）
- **重新评估触发条件**：样本量到多少该改用多评委平均、权重是否该按业务反馈调整、是否引入 LLM 预评分做初筛、Word 评审包是否可下线

- [ ] **Step 3: 敏感信息扫描**

按 AGENTS.md「公开仓库约束」扫描待提交文件：密钥 / 企业敏感数据 / 个人信息 / 运行时数据。重点检查 `storage/*.db` 未被 `git add`。

- [ ] **Step 4: 更新共享文档**

`docs/CHANGELOG.md` 加本模块条目；`docs/PROJECT_STATE.md` 更新当前能力与测试基线（数字取 Step 1 实际结果）。

- [ ] **Step 5: 推送分支**

```bash
git push origin feat/mvp05-cost
```

- [ ] **Step 6: 记录交付信息**

分支名、最新 Commit SHA、GitHub 分支链接、测试结果实际数字，回报给用户。

**报告要求**：写 `task-6-report.md`，包含 ① 状态行；② 全量回归真实数字与耗时；③ 敏感扫描逐项结论；④ ADR 路径；⑤ commit SHA 与 push 结果。

---

## Self-Review

**1. Spec coverage**：3 维度打分（Task 1/4）、否决项（Task 1/3/4）、绑定 article_id 与 config_hash（Task 1/2）、版本对比显示（Task 3/5）、重复提交更新（Task 1）、老文章 config_hash 可空（Task 1/2）——全部有任务覆盖。Word 评审包保留为非目标，不涉及改动。

**2. Step scan**：每个 Step 是一个可验证动作；代码 Step 只给签名/表名/字段/公式，不给函数体（除 SQL 冲突策略这类签名无法决定的写法）。

**3. Type consistency**：`BusinessReviewRequest` / `BusinessReviewLedger` / `weighted()` / `score_for_hash()` / `compare(..., reviews=...)` 在 Task 1→2→3 中名称一致；`business_score` / `business_review_count` 在 Task 3（后端）与 Task 5（前端）一致。

**4. Review Focus**：5 条各有测试——分数越界(Task1)、null hash(Task1/2 直接单测 `_resolve_config_hash` 全空返回 None)、哈希解析忽略 eval 行与空哈希(Task2 两条单测)、否决排除(Task1/3)、重复提交(Task1)。

**5. Proportion**：设计文档约 90 行，本计划约 300 行，代码骨架以测试断言和签名为主，未逐行抄实现，比例合理。

**6. Post-review correction (Task 1, review round 1)**：Task reviewer 发现 brief 里
`test_scores_out_of_range_rejected` 用 `try/except Exception: pass` 把 `assert False`
也吞掉，是永真测试（plan-mandated Important finding）。已把 plans 与
`task-1-brief.md` 中该测试改为 `pytest.raises(ValidationError)` 覆盖三维度的
上下界（0/6）。生产代码 `Field(ge=1,le=5)` 本身正确，无需改。
