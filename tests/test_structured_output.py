"""Structured Outputs 测试（ADR-010）。

验证：
- invoke_structured(strict_output=True) 传 response_format
- 平台不支持时自动降级
- schema 正确生成
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = r'D:\桌面\昆吾电力项目\PowerCopy-V2-mvp05'
sys.path.insert(0, ROOT)

from pydantic import BaseModel, ConfigDict, Field
from powercopy.core.llm import LLMClient


class SimpleSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1)
    count: int = Field(ge=0)


def _client():
    c = LLMClient.__new__(LLMClient)
    c.model = 'test-model'
    c.retry_policy = MagicMock()
    c.retry_policy.max_attempts = 1
    c.client = MagicMock()
    return c


def test_schema_generation():
    schema = SimpleSchema.model_json_schema()
    assert 'answer' in schema['properties']
    assert schema['additionalProperties'] is False


def test_strict_output_passes_response_format():
    """strict_output=True 时，response_format 被传给 API。"""
    c = _client()
    captured = {}

    def fake_execute(**kwargs):
        captured.update(kwargs)
        return {'content': '{"answer":"x","count":1}'}

    with patch.object(c, '_execute', side_effect=fake_execute):
        c.invoke_structured(
            [{'role': 'user', 'content': 'q'}],
            SimpleSchema,
            strict_output=True,
        )

    rf = captured.get('response_format')
    assert rf is not None
    assert rf['type'] == 'json_schema'
    assert rf['json_schema']['strict'] is True
    assert 'answer' in rf['json_schema']['schema']['properties']


def test_default_mode_keeps_prompt_instruction():
    """默认模式（strict_output=False）不传 response_format。"""
    c = _client()
    captured = {}

    def fake_execute(**kwargs):
        captured.update(kwargs)
        return {'content': '{"answer":"x","count":1}'}

    with patch.object(c, '_execute', side_effect=fake_execute):
        c.invoke_structured(
            [{'role': 'user', 'content': 'q'}],
            SimpleSchema,
        )

    assert captured.get('response_format') is None
    # 提示词里带 schema
    msgs = captured['messages']
    assert any('JSON Schema' in str(m.get('content', '')) for m in msgs)


def test_fallback_on_unsupported():
    """平台不支持 response_format 时自动降级。"""
    c = _client()
    calls = []

    def fake_execute(**kwargs):
        calls.append(kwargs)
        if kwargs.get('response_format') is not None:
            raise RuntimeError('Unrecognized request argument: response_format')
        return {'content': '{"answer":"x","count":1}'}

    with patch.object(c, '_execute', side_effect=fake_execute):
        result = c.invoke_structured(
            [{'role': 'user', 'content': 'q'}],
            SimpleSchema,
            strict_output=True,
        )

    assert len(calls) == 2
    assert calls[0].get('response_format') is not None
    assert calls[1].get('response_format') is None
    assert result['content'] == '{"answer":"x","count":1}'


def test_no_fallback_on_model_error():
    """非结构化输出错误不降级（避免吞掉真实模型错误）。"""
    c = _client()

    def fake_execute(**kwargs):
        raise RuntimeError('APIConnectionError: network down')

    with patch.object(c, '_execute', side_effect=fake_execute):
        try:
            c.invoke_structured(
                [{'role': 'user', 'content': 'q'}],
                SimpleSchema,
                strict_output=True,
            )
            assert False, '应该抛出异常'
        except RuntimeError as e:
            assert 'network down' in str(e)
