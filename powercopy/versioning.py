"""提示词与配置版本标识（ADR-013）。

用途：每次生成自动打上版本标签，让改提示词/换模型后的
新旧版本指标可以自动分组对比。

约定：**改动任何提示词，必须把对应版本 +1**。
审核提示词改了不递增 → 版本哈希不变 → 无法区分效果差异。
"""

from __future__ import annotations

import hashlib
import json

# ---- 提示词版本（改提示词必须 +1）----

RESEARCH_PROMPT_VERSION = "research-v2"
COPYWRITING_PROMPT_VERSION = "copywriting-v2"
REVIEW_PROMPT_VERSION = "review-v1"
REVISION_PROMPT_VERSION = "revision-v1"


def compute_config_hash(
    *,
    model: str,
    max_revisions: int,
    target_chars: int,
    research_prompt_version: str = RESEARCH_PROMPT_VERSION,
    copywriting_prompt_version: str = COPYWRITING_PROMPT_VERSION,
    review_prompt_version: str = REVIEW_PROMPT_VERSION,
    revision_prompt_version: str = REVISION_PROMPT_VERSION,
) -> str:
    """计算版本配置哈希。

    相同配置永远得到相同哈希 → 可自动归到同一版本桶。
    """

    payload = {
        "model": model,
        "research": research_prompt_version,
        "copywriting": copywriting_prompt_version,
        "review": review_prompt_version,
        "revision": revision_prompt_version,
        "max_revisions": max_revisions,
        "target_chars": target_chars,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def prompt_versions() -> dict:
    """返回当前所有提示词版本，用于 JSON 记录。"""

    return {
        "research": RESEARCH_PROMPT_VERSION,
        "copywriting": COPYWRITING_PROMPT_VERSION,
        "review": REVIEW_PROMPT_VERSION,
        "revision": REVISION_PROMPT_VERSION,
    }


__all__ = [
    "RESEARCH_PROMPT_VERSION",
    "COPYWRITING_PROMPT_VERSION",
    "REVIEW_PROMPT_VERSION",
    "REVISION_PROMPT_VERSION",
    "compute_config_hash",
    "prompt_versions",
]
