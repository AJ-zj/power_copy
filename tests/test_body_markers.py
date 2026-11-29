"""正文内部标记剥离测试。

模型的证据编号是给编辑追溯用的，不该出现在给读者看的正文里。
"""

from __future__ import annotations

from powercopy.copywriting.agent import _strip_internal_markers


class TestStripInternalMarkers:
    def test_single_evidence_id(self):
        assert _strip_internal_markers(
            "环境价值随交易转移（305e33627b345950）"
        ) == "环境价值随交易转移"

    def test_multiple_evidence_ids(self):
        assert _strip_internal_markers(
            "优先结算（5823ee8528a496f2、5ec03058177a1f97）"
        ) == "优先结算"

    def test_square_bracket_evidence_id(self):
        assert _strip_internal_markers(
            "内容 [a0245dff5febd2fd] 结束"
        ) == "内容 结束"

    def test_source_marker(self):
        assert "资料" not in _strip_internal_markers("见 [资料 3] 内容")

    def test_claim_id(self):
        assert _strip_internal_markers(
            "注册在5个工作日内审查（c-q1-2）"
        ) == "注册在5个工作日内审查"

    def test_normal_text_unchanged(self):
        text = "正常正文不改动，保持原样。"
        assert _strip_internal_markers(text) == text

    def test_real_world_paragraph(self):
        body = (
            "一、规则层面，参与绿电交易能得到什么\n"
            "（1）绿色环境权益随交易划转到用户侧。（305e33627b345950）\n"
            "（2）绿证划转到买方账户。（8599ff322a9c7152）"
        )
        cleaned = _strip_internal_markers(body)
        assert "305e33627b345950" not in cleaned
        assert "8599ff322a9c7152" not in cleaned
        assert "绿色环境权益随交易划转到用户侧" in cleaned
        assert "一、规则层面" in cleaned

    def test_no_double_spaces_left(self):
        cleaned = _strip_internal_markers("混合 内容（a0245dff5febd2fd） 以及")
        assert "  " not in cleaned
