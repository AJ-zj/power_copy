"""查询 Hello-Agents 教程原文（按关键词）。

用法：
    python scripts/query_agents_ref.py "RRF"
    python scripts/query_agents_ref.py "上下文工程" --chapter 9
    python scripts/query_agents_ref.py "ReAct" -n 10

从 _refs/hello-agents/docs 中搜索中文章节 markdown，
返回文件名 + 行号 + 命中行上下文，用于快速定位知识点。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF_DOCS = ROOT.parent / "_refs" / "hello-agents" / "docs"


def main() -> int:
    parser = argparse.ArgumentParser(description="查询 Hello-Agents 教程")
    parser.add_argument("keyword", help="搜索关键词")
    parser.add_argument("--chapter", default="", help="限定章节号，如 9 或 chapter9")
    parser.add_argument("-n", type=int, default=6, help="最多显示几条命中")
    args = parser.parse_args()

    if not REF_DOCS.is_dir():
        print(f"教程目录不存在：{REF_DOCS}", file=sys.stderr)
        print("请先 clone：git clone https://github.com/datawhalechina/hello-agents.git")
        return 2

    # 只搜中文正文章节（避免中英文重复），排除 README 等
    files = [
        p for p in REF_DOCS.rglob("第*章*.md")
        if re.search(r"第[一二三四五六七八九十]+章", p.name)
    ]
    if args.chapter:
        ch = args.chapter.replace("chapter", "")
        files = [p for p in files if p.parent.name == f"chapter{ch}"]

    pattern = re.compile(re.escape(args.keyword), re.IGNORECASE)
    total = 0
    shown = 0

    for path in sorted(files):
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines):
            if not pattern.search(line):
                continue
            total += 1
            if shown >= args.n:
                continue
            shown += 1
            rel = path.relative_to(REF_DOCS)
            # 取前一行做上下文（如果是标题或空行则跳过）
            context = ""
            if i > 0 and lines[i - 1].strip() and not lines[i - 1].startswith("#"):
                context = f"    ↳ 上文: {lines[i-1].strip()[:70]}"
            print(f"\n{rel}:L{i + 1}")
            print(f"  {line.strip()[:160]}")
            if context:
                print(context)

    print(f"\n共 {total} 处命中，显示 {shown} 条。")
    if total > shown:
        print(f"缩小范围：加 --chapter <章节号> 或换更精确的关键词。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
