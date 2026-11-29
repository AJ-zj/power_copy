"""版本标识与对比测试（ADR-013）。"""
import sys
from pathlib import Path

ROOT = r'D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05'
sys.path.insert(0, ROOT)
from powercopy.versioning import compute_config_hash, prompt_versions
from powercopy.ledger import QualityLedger


def test_hash_stable():
    a = compute_config_hash(model='m', max_revisions=1, target_chars=800)
    b = compute_config_hash(model='m', max_revisions=1, target_chars=800)
    assert a == b
    assert len(a) == 12


def test_hash_changes_with_model():
    a = compute_config_hash(model='m1', max_revisions=1, target_chars=800)
    b = compute_config_hash(model='m2', max_revisions=1, target_chars=800)
    assert a != b


def test_hash_changes_with_prompt_version():
    a = compute_config_hash(model='m', max_revisions=1, target_chars=800,
                            research_prompt_version='research-v1')
    b = compute_config_hash(model='m', max_revisions=1, target_chars=800,
                            research_prompt_version='research-v2')
    assert a != b


def test_hash_changes_with_config():
    a = compute_config_hash(model='m', max_revisions=1, target_chars=800)
    b = compute_config_hash(model='m', max_revisions=2, target_chars=800)
    assert a != b


def test_prompt_versions():
    v = prompt_versions()
    assert 'research' in v and 'copywriting' in v


def test_record_with_version(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    h = compute_config_hash(model='m', max_revisions=1, target_chars=800)
    q.record(request_id='r1', config_hash=h,
             prompt_versions={'research': 'research-v2'},
             points_total=10, citations_ok=9, duration_ms=5000)
    stats = q.version_stats()
    assert len(stats) == 1
    assert stats[0]['config_hash'] == h
    assert stats[0]['runs'] == 1


def test_compare_versions(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    ha = compute_config_hash(model='m', max_revisions=1, target_chars=800,
                             research_prompt_version='research-v1')
    hb = compute_config_hash(model='m', max_revisions=1, target_chars=800,
                             research_prompt_version='research-v2')
    # A 版：通过率 0.8，耗时 10000
    q.record(request_id='a1', config_hash=ha, points_total=10,
             citations_ok=8, duration_ms=10000, total_tokens=1000)
    # B 版：通过率 1.0，耗时 8000（更好）
    q.record(request_id='b1', config_hash=hb, points_total=10,
             citations_ok=10, duration_ms=8000, total_tokens=900)

    result = q.compare(ha, hb)
    assert result['a']['citation_pass_rate'] == 0.8
    assert result['b']['citation_pass_rate'] == 1.0
    assert result['delta']['citation_pass_rate'] == 0.2
    assert result['delta']['avg_duration_ms'] == -2000


def test_eval_excluded_from_version_stats(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    h = 'abc123'
    q.record(request_id='eval1', config_hash=h, is_eval=True)
    q.record(request_id='live1', config_hash=h, is_eval=False)
    stats = q.version_stats()
    assert stats[0]['runs'] == 1  # 只算线上，评测集排除
