"""文案台账与管理配置专项测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from powercopy.ledger import (
    AdminConfig,
    ArticleStatus,
    ContentLedger,
)


@pytest.fixture()
def ledger(tmp_path):
    return ContentLedger(tmp_path / "content.db")


@pytest.fixture()
def admin(tmp_path):
    return AdminConfig(tmp_path / "admin.db")


def make_article(ledger, article_id="art-test000000001", **overrides):
    payload = {
        "article_id": article_id,
        "topic": "安徽调频",
        "title": "初稿标题",
        "body": "初稿正文。" * 20,
        "task_id": "task-x",
        "mode": "live",
        "model_name": "glm-5.3",
        "input_tokens": 1000,
        "output_tokens": 500,
        "total_tokens": 1500,
        "estimated_cost": "0.50",
    }
    payload.update(overrides)
    return ledger.create_article(**payload)


# ==========================================================================
# 1. 创建与版本链
# ==========================================================================
class TestArticleCreation:
    def test_create_v1(self, ledger):
        vid = make_article(ledger)
        art = ledger.get_article("art-test000000001")
        assert art["status"] == ArticleStatus.DRAFT.value
        assert art["final_version_id"] == vid
        assert art["total_tokens"] == 1500
        assert len(ledger.list_versions("art-test000000001")) == 1

    def test_auto_review_sets_pending(self, ledger):
        make_article(ledger, auto_review=True, auto_reason="机器审核通过")
        art = ledger.get_article("art-test000000001")
        assert art["status"] == ArticleStatus.PENDING_REVIEW.value
        actions = [log["action"] for log in art["review_logs"]]
        assert "machine_review" in actions

    def test_revision_does_not_overwrite(self, ledger):
        make_article(ledger)
        v1_body = ledger.get_article(
            "art-test000000001"
        )["final"]["body"]
        v2 = ledger.add_version(
            "art-test000000001", title="修订", body="全新正文内容"
        )
        art = ledger.get_article("art-test000000001")
        assert len(ledger.list_versions("art-test000000001")) == 2
        assert art["final_version_id"] == v2
        # v1 版本体仍保留且可查（修订不覆盖）
        versions = ledger.list_versions("art-test000000001")
        assert [v["version_no"] for v in versions] == [1, 2]
        v1 = ledger.get_version(versions[0]["version_id"])
        assert v1["body"] == v1_body
        v2_body = ledger.get_version(v2)["body"]
        assert v2_body != v1_body

    def test_char_count_computed(self, ledger):
        make_article(ledger, body="一二三四五六七八九十")
        art = ledger.get_article("art-test000000001")
        assert art["char_count"] == 10


def json_loads_body(ledger, logs):
    return logs[0]["comment"] if logs else ""


# ==========================================================================
# 2. 审核流程
# ==========================================================================
class TestReview:
    def test_approve_flow(self, ledger):
        make_article(ledger, auto_review=True)
        ledger.review(
            "art-test000000001", action="approved",
            reviewer="张三", comment="达标",
        )
        art = ledger.get_article("art-test000000001")
        assert art["status"] == ArticleStatus.APPROVED.value
        assert any(
            log["action"] == "approved" and log["reviewer"] == "张三"
            for log in art["review_logs"]
        )

    def test_reject_then_approve(self, ledger):
        make_article(ledger, auto_review=True)
        ledger.review("art-test000000001", action="rejected", reviewer="a")
        ledger.review("art-test000000001", action="approved", reviewer="b")
        art = ledger.get_article("art-test000000001")
        assert art["status"] == "approved"
        assert len(art["review_logs"]) == 3  # machine + rejected + approved

    def test_invalid_action_rejected(self, ledger):
        make_article(ledger)
        with pytest.raises(ValueError, match="非法审核动作"):
            ledger.review("art-test000000001", action="publish")

    def test_unknown_article(self, ledger):
        with pytest.raises(KeyError):
            ledger.review("art-nope", action="approved")


# ==========================================================================
# 3. 导出门槛
# ==========================================================================
class TestExport:
    def test_approved_can_export(self, ledger):
        make_article(ledger, auto_review=True)
        ledger.review("art-test000000001", action="approved", reviewer="李四")
        speech = ledger.export_speech("art-test000000001")
        assert speech["char_count"] > 0
        assert speech["reviewed_by"] == "李四"
        assert speech["estimated_seconds"] > 0

    def test_unapproved_cannot_export(self, ledger):
        make_article(ledger)  # draft
        with pytest.raises(PermissionError, match="NOT_APPROVED"):
            ledger.export_speech("art-test000000001")

    def test_rejected_cannot_export(self, ledger):
        make_article(ledger, auto_review=True)
        ledger.review("art-test000000001", action="rejected", reviewer="x")
        with pytest.raises(PermissionError):
            ledger.export_speech("art-test000000001")


# ==========================================================================
# 4. 列表与筛选
# ==========================================================================
class TestListing:
    def test_list_and_filter_status(self, ledger):
        make_article(ledger, article_id="art-a000000000000001")
        make_article(
            ledger,
            article_id="art-b000000000000002",
            auto_review=True,
        )
        ledger.review("art-b000000000000002", action="approved", reviewer="x")

        drafts = ledger.list_articles(status="draft")
        approved = ledger.list_articles(status="approved")
        assert len(drafts) == 1
        assert len(approved) == 1

    def test_keyword_filter(self, ledger):
        make_article(ledger, topic="安徽调频")
        make_article(
            ledger, article_id="art-c000000000000003", topic="绿电交易"
        )
        hits = ledger.list_articles(keyword="安徽")
        assert len(hits) == 1
        assert hits[0]["topic"] == "安徽调频"

    def test_stats(self, ledger):
        make_article(ledger, auto_review=True)
        stats = ledger.stats()
        assert stats["total_articles"] == 1
        assert stats["by_status"].get("pending_review") == 1


# ==========================================================================
# 5. 管理配置
# ==========================================================================
class TestAdminConfig:
    def test_defaults_seeded(self, admin):
        settings = admin.all_settings()
        keys = {s["key"] for s in settings}
        assert "model.name" in keys
        assert "budget.daily_requests" in keys
        assert "generation.target_chars" in keys

    def test_get_set_setting(self, admin):
        assert admin.get_setting("generation.target_chars") == "800"
        admin.set_setting("generation.target_chars", "700")
        assert admin.get_setting("generation.target_chars") == "700"

    def test_set_unknown_key_fails(self, admin):
        with pytest.raises(KeyError):
            admin.set_setting("nope.key", "1")

    def test_category_filter(self, admin):
        model_settings = admin.all_settings(category="model")
        assert all(s["category"] == "model" for s in model_settings)
        assert len(model_settings) >= 3

    def test_add_and_list_sources(self, admin):
        admin.add_source(
            source_key="test_src", name="测试源",
            allowed_host="example.test", target_key="t1",
            url="https://example.test/a",
        )
        sources = admin.list_sources()
        assert len(sources) == 1
        assert sources[0]["confirmed"] == 0

    def test_confirm_flow(self, admin):
        admin.add_source(
            source_key="s", name="n", allowed_host="h",
            target_key="t", url="https://h/a",
        )
        assert admin.confirm_source("s", "t", note="确认") is True
        row = admin.get_source("s", "t")
        assert row["confirmed"] == 1
        assert "确认" in row["confirmed_note"]

    def test_enable_toggle(self, admin):
        admin.add_source(
            source_key="s", name="n", allowed_host="h",
            target_key="t", url="https://h/a",
        )
        assert admin.set_source_enabled("s", "t", False) is True
        assert admin.get_source("s", "t")["enabled"] == 0

    def test_invalid_frequency(self, admin):
        with pytest.raises(ValueError, match="非法频率"):
            admin.add_source(
                source_key="s", name="n", allowed_host="h",
                target_key="t", url="https://h/a", frequency="hourly",
            )

    def test_invalid_content_kind(self, admin):
        with pytest.raises(ValueError, match="非法类型"):
            admin.add_source(
                source_key="s", name="n", allowed_host="h",
                target_key="t", url="https://h/a", content_kind="blog",
            )

    def test_import_builtin_sources(self, admin):
        count = admin.import_from_builtin_sources()
        assert count >= 3
        # 全部待确认
        assert all(s["confirmed"] == 0 for s in admin.list_sources())
        # 列表页频率为 daily
        index_rows = [
            s for s in admin.list_sources() if s["content_kind"] == "index"
        ]
        assert all(s["frequency"] == "daily" for s in index_rows)

    def test_delete_source(self, admin):
        admin.add_source(
            source_key="s", name="n", allowed_host="h",
            target_key="t", url="https://h/a",
        )
        assert admin.delete_source("s", "t") is True
        assert admin.get_source("s", "t") is None
