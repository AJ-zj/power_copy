"""验证缓存命中跳过事实提取的 LLM 调用（ADR-011）。

用计数 FakeLLM，证明：
- 第一次：cache miss → 提取调用发生
- 第二次：cache hit → 提取调用不发生
"""
import sys
from pathlib import Path

ROOT = r'D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05'
sys.path.insert(0, ROOT)

from powercopy.ledger import KnowledgeCache, make_cache_key
from powercopy.research.agent import ResearchAgent, EXTRACTOR_PROMPT


class CountingLLM:
    def __init__(self):
        self.extract_calls = 0
        self.model = 'test-model'

    def invoke_structured(self, messages, schema, **kw):
        self.extract_calls += 1
        import json, re
        # 从 prompt 里回显真实的 evidence_id，模拟模型正确引用
        ids = re.findall(r'"evidence_id":\s*"([0-9a-f]{16})"', messages[-1]['content'])
        ids = ids or ['a' * 16]
        return {'content': json.dumps({
            'claims': [{'statement': '事实', 'evidence_ids': ids}]
        }, ensure_ascii=False)}


HITS = [{
    'policy_id': 'p1', 'version': 1, 'chunk_id': 'c1',
    'start': 0, 'end': 10, 'title': '标题',
    'text': '政策原文' * 3, 'content_sha256': 'abc123',
}]


class Ctx:
    class Budget:
        def stop_reason(self): return None
    budget = Budget()


def test_cache_hit_skips_llm(tmp_path):
    cache = KnowledgeCache(tmp_path / 'k.db')
    llm = CountingLLM()

    agent = ResearchAgent.__new__(ResearchAgent)
    agent.knowledge_cache = cache
    agent.llm = llm

    # 第一次：miss，调 LLM
    r1 = agent._call_extractor(Ctx(), '问题', HITS)
    assert llm.extract_calls == 1
    assert len(r1) == 1

    # 第二次：hit，不调 LLM
    r2 = agent._call_extractor(Ctx(), '问题', HITS)
    assert llm.extract_calls == 1, '缓存命中不应再调 LLM'
    assert len(r2) == 1
    assert r2 == r1

    # 缓存统计确认有命中
    assert cache.stats()['total_hits'] >= 1


def test_policy_change_invalidates_cache(tmp_path):
    cache = KnowledgeCache(tmp_path / 'k.db')
    llm = CountingLLM()

    agent = ResearchAgent.__new__(ResearchAgent)
    agent.knowledge_cache = cache
    agent.llm = llm

    agent._call_extractor(Ctx(), '问题', HITS)
    assert llm.extract_calls == 1

    # 政策内容变了（哈希不同）→ 新 key → 重新调用
    changed = [dict(HITS[0], content_sha256='xyz999')]
    agent._call_extractor(Ctx(), '问题', changed)
    assert llm.extract_calls == 2, '政策更新后应重新提取'


def test_no_cache_always_calls_llm(tmp_path):
    llm = CountingLLM()
    agent = ResearchAgent.__new__(ResearchAgent)
    agent.knowledge_cache = None
    agent.llm = llm

    agent._call_extractor(Ctx(), '问题', HITS)
    agent._call_extractor(Ctx(), '问题', HITS)
    assert llm.extract_calls == 2, '无缓存时每次都应调用'
