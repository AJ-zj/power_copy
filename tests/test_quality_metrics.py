"""生成质量指标台账测试。"""
import sys
from pathlib import Path

ROOT = r'D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05'
sys.path.insert(0, ROOT)
from powercopy.ledger import QualityLedger


def test_record_and_idempotent(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    q.record(request_id='r1', model='gpt', mode='live',
             final_status='pending_review', evidence_count=7,
             claims_total=10, claims_verified=9, points_total=8,
             citations_ok=8, review_status='passed', duration_ms=5000,
             total_tokens=1000)
    # 重复写入幂等
    q.record(request_id='r1', model='gpt', mode='live',
             final_status='pending_review', evidence_count=7)
    s = q.summary()
    assert s['runs_in_window'] == 1
    assert s['avg_evidence_count'] == 7.0


def test_citation_pass_rate(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    q.record(request_id='r1', points_total=10, citations_ok=9)
    s = q.summary()
    assert s['citation_pass_rate'] == 0.9


def test_aborted_counted(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    q.record(request_id='r1', final_status='aborted', aborted=True)
    q.record(request_id='r2', final_status='pending_review', aborted=False)
    s = q.summary()
    assert s['runs_in_window'] == 2
    assert s['aborted_in_window'] == 1


def test_recent_records(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    for i in range(3):
        q.record(request_id=f'r{i}', claims_verified=i + 1)
    s = q.summary()
    assert len(s['recent']) == 3
    assert s['recent'][0]['request_id'] == 'r2'


def test_empty_summary(tmp_path):
    q = QualityLedger(tmp_path / 'q.db')
    s = q.summary()
    assert s['runs_in_window'] == 0
    assert s['citation_pass_rate'] is None
