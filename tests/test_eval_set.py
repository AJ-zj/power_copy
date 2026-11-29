"""评测集加载与判定测试（ADR-014）。"""
import json
import sys
from pathlib import Path

ROOT = r'D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05'
sys.path.insert(0, ROOT)
from powercopy.eval.evalset import (
    EvalCriteria, EvalCase, EvalSet, load_eval_set, evaluate_case,
)


def test_load_example_set():
    s = load_eval_set(ROOT + '/config/eval_set.json')
    assert len(s.cases) == 3
    assert s.default_criteria.min_citation_pass_rate == 0.9


def test_custom_criteria(tmp_path):
    p = tmp_path / 'set.json'
    p.write_text(json.dumps({
        'default_criteria': {'min_citation_pass_rate': 0.7, 'min_evidence_count': 1},
        'cases': [{'id': 'c1', 'topic': '测试'}],
    }, ensure_ascii=False), encoding='utf-8')
    s = load_eval_set(p)
    assert s.default_criteria.min_citation_pass_rate == 0.7
    assert s.default_criteria.min_evidence_count == 1


def test_duplicate_ids_rejected(tmp_path):
    p = tmp_path / 'set.json'
    p.write_text(json.dumps({
        'cases': [{'id': 'x', 'topic': 'a'}, {'id': 'x', 'topic': 'b'}],
    }), encoding='utf-8')
    try:
        load_eval_set(p)
        assert False, '重复 id 应被拒绝'
    except ValueError:
        pass


def _result(status='pending_review', body='绿证 环境价值 结算', points=10, ok=10,
            evidence=5, duration=60000):
    return {
        'task_id': 'task-x', 'status': status,
        'content_draft': {'body': body},
        'research_statistics': {'evidence_items_total': evidence},
        'draft_statistics': {'key_points_total': points,
                             'key_points_bound_to_evidence': ok},
        'stage_timings_ms': {'research_ms': duration / 2, 'draft_ms': duration / 2},
    }


def test_passing_case():
    case = EvalCase(id='c1', topic='t', expect_keywords=['绿证', '结算'],
                    expect_min_chars=5)
    r = evaluate_case(case, EvalCriteria(), _result())
    assert r['passed'], r['checks']
    assert all(r['checks'].values())


def test_aborted_fails():
    case = EvalCase(id='c1', topic='t')
    r = evaluate_case(case, EvalCriteria(), _result(status='aborted'))
    assert not r['passed']
    assert not r['checks']['not_aborted']


def test_low_citation_rate_fails():
    case = EvalCase(id='c1', topic='t')
    r = evaluate_case(case, EvalCriteria(), _result(points=10, ok=5))
    assert not r['checks']['citation_rate']
    assert r['details']['citation_pass_rate'] == 0.5


def test_missing_keyword_fails():
    case = EvalCase(id='c1', topic='t', expect_keywords=['绿证', '容量电费'])
    r = evaluate_case(case, EvalCriteria(), _result())
    assert not r['checks']['keywords']
    assert '容量电费' in r['details']['missing_keywords']


def test_custom_criteria_per_case():
    case = EvalCase(id='c1', topic='t',
                    criteria=EvalCriteria(min_citation_pass_rate=0.3))
    # 0.5 的通过率，对默认 0.9 不合格，但对该用例的 0.3 合格
    r = evaluate_case(case, EvalCriteria(), _result(points=10, ok=5))
    assert r['checks']['citation_rate']


def test_duration_limit():
    case = EvalCase(id='c1', topic='t')
    r = evaluate_case(case, EvalCriteria(max_duration_ms=1000), _result(duration=60000))
    assert not r['checks']['duration']
