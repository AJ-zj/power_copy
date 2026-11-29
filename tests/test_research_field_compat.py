"""事实提取的字段兼容性测试。

模型可能返回 fact/evidence_id（单个），而历史代码只认
statement/evidence_ids（数组），导致事实被静默丢弃。
"""
from powercopy.research.agent import ResearchAgent
from powercopy.research.contracts import (
    ResearchQuestion, EvidenceItem, EvidenceStatus,
)


def _item(eid):
    return EvidenceItem(
        evidence_id=eid, policy_id="p1", document_id="d1", version=1,
        chunk_id="c1", source_url="https://example.invalid/a", title="t",
        exact_quote="原文", start=0, end=2, page=None,
        content_sha256="0"*64, status=EvidenceStatus.VERIFIED,
    )


class FakeExtractor:
    def __init__(self, raw):
        self.raw = raw
    def extract(self, question, hits, evidence_by_id):
        return self.raw


def _agent(raw):
    a = ResearchAgent.__new__(ResearchAgent)
    a.extractor = FakeExtractor(raw)
    return a


Q = ResearchQuestion(question_id="q1", text="测试问题", answered=False)
E = {"a"*16: _item("a"*16)}


def test_statement_array_form():
    a = _agent([{"statement": "事实", "evidence_ids": ["a"*16]}])
    claims, ok = a._extract(None, Q, [], E, [])
    assert ok and len(claims) == 1


def test_fact_single_id_form():
    """GPT 实际返回形式：fact + evidence_id（字符串）。"""
    a = _agent([{
        "fact": "辅助服务分为基本和有偿两类",
        "evidence_id": "a"*16,
        "exact_quote": "第六条 辅助服务分为基本辅助服务和有偿辅助服务。",
    }])
    claims, ok = a._extract(None, Q, [], E, [])
    assert ok and len(claims) == 1
    assert claims[0].statement == "辅助服务分为基本和有偿两类"
    assert claims[0].evidence_ids == ["a"*16]


def test_both_fields_prefer_statement():
    a = _agent([{
        "statement": "标准字段", "fact": "备用字段",
        "evidence_ids": ["a"*16],
    }])
    claims, ok = a._extract(None, Q, [], E, [])
    assert claims[0].statement == "标准字段"


def test_invalid_evidence_id_dropped():
    a = _agent([{"fact": "事实", "evidence_id": "f"*16}])
    claims, ok = a._extract(None, Q, [], E, [])
    assert not ok and not claims
