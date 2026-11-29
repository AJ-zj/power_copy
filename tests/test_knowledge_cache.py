"""知识摘要缓存测试（ADR-011）。

只缓存事实摘要，不缓存文案；政策更新或换模型自动失效。
"""
import sys
from pathlib import Path

ROOT = r'D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05'
sys.path.insert(0, ROOT)
from powercopy.ledger import KnowledgeCache, make_cache_key


def test_cache_key_changes_with_content():
    a = make_cache_key(evidence_id='e1', content_sha256='aaa', model='m1')
    b = make_cache_key(evidence_id='e1', content_sha256='bbb', model='m1')
    assert a != b


def test_cache_key_changes_with_model():
    a = make_cache_key(evidence_id='e1', content_sha256='aaa', model='m1')
    b = make_cache_key(evidence_id='e1', content_sha256='aaa', model='m2')
    assert a != b


def test_miss_returns_none(tmp_path):
    c = KnowledgeCache(tmp_path / 'k.db')
    assert c.get('nonexistent') is None


def test_put_and_get(tmp_path):
    c = KnowledgeCache(tmp_path / 'k.db')
    key = make_cache_key(evidence_id='e1', content_sha256='aaa', model='m1')
    facts = [{'statement': '绿电交易分开结算', 'evidence_ids': ['e1']}]
    c.put(key, evidence_id='e1', content_sha256='aaa', model='m1', facts=facts)
    assert c.get(key) == facts


def test_hit_count_increments(tmp_path):
    c = KnowledgeCache(tmp_path / 'k.db')
    key = make_cache_key(evidence_id='e1', content_sha256='aaa', model='m1')
    c.put(key, evidence_id='e1', content_sha256='aaa', model='m1', facts=[])
    c.get(key)
    c.get(key)
    assert c.stats()['total_hits'] == 2


def test_policy_update_creates_new_key(tmp_path):
    """政策内容变了 → 新 key，旧缓存不再命中。"""
    c = KnowledgeCache(tmp_path / 'k.db')
    old = make_cache_key(evidence_id='e1', content_sha256='old', model='m1')
    new = make_cache_key(evidence_id='e1', content_sha256='new', model='m1')
    c.put(old, evidence_id='e1', content_sha256='old', model='m1',
          facts=[{'statement': '旧政策'}])
    assert c.get(old) is not None
    assert c.get(new) is None


def test_model_change_creates_new_key(tmp_path):
    c = KnowledgeCache(tmp_path / 'k.db')
    old = make_cache_key(evidence_id='e1', content_sha256='aaa', model='gpt-5.5')
    new = make_cache_key(evidence_id='e1', content_sha256='aaa', model='gpt-6')
    c.put(old, evidence_id='e1', content_sha256='aaa', model='gpt-5.5',
          facts=[{'statement': '旧模型提取'}])
    assert c.get(old) is not None
    assert c.get(new) is None


def test_stats(tmp_path):
    c = KnowledgeCache(tmp_path / 'k.db')
    for i in range(3):
        key = make_cache_key(evidence_id=f'e{i}', content_sha256='a', model='m')
        c.put(key, evidence_id=f'e{i}', content_sha256='a', model='m', facts=[])
    assert c.stats()['entries'] == 3
