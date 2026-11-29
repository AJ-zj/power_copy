# ADR-014：固定评测集与可自定义成功标准

| 项 | 内容 |
|---|---|
| 状态 | Proposed |
| 日期 | 2026-11-29 |
| 决策者 | 本项目 |

## 背景

ADR-013 做了版本标识，但"改了提示词/模型后哪个好"仍缺客观基准：
- 线上样本少、波动大
- 没有一组固定题目可重复跑
- "成功"没有明确定义——现在是人工凭感觉

用户要求：
1. 支持自定义构建测试集
2. 支持自定义成功标准

## 备选方案

| 方案 | 优点 | 缺点 |
|---|---|---|
| A. 只做线上分组统计 | 真实 | 样本少，无法在改版后快速回归 |
| B. 固定评测集 + JSON 配置成功标准 | 可重复、客观、可自定义 | 需要维护测试集；客观指标不等于业务质量 |
| C. 让 LLM 当评委打分 | 能测语义质量 | 评委本身不稳定，且成本高 |

## 决策

**采用方案 B**：固定评测集，测试集与成功标准都用 JSON 配置，可自定义。

### 1. 测试集格式（`config/eval_set.json`）

```json
{
  "version": "evalset-v1",
  "cases": [
    {
      "id": "green-power-01",
      "topic": "工商业用电企业参与绿电交易有什么好处？",
      "target_audience": "工商业用电企业",
      "region": "安徽",
      "expect_keywords": ["绿证", "环境价值", "结算"],
      "expect_min_chars": 600,
      "note": "绿电交易主题，必须覆盖绿证与环境价值"
    }
  ]
}
```

每个 case 的字段：
- `topic` / `target_audience` / `region` / `purpose`：直接传给工作流
- `expect_keywords`：正文应包含的关键词（可自定义）
- `expect_min_chars`：正文最少字数（可自定义）
- `note`：说明

### 2. 成功标准（每个 case 可覆盖全局默认）

```json
{
  "default_criteria": {
    "must_not_abort": true,
    "min_citation_pass_rate": 0.9,
    "min_evidence_count": 3,
    "expect_keywords_all": true,
    "max_duration_ms": 600000
  }
}
```

标准全部基于**客观可测字段**：
- `must_not_abort`：不能证据不足中止
- `min_citation_pass_rate`：引用校验通过率下限
- `min_evidence_count`：最少召回证据数
- `expect_keywords_all`：正文是否含全部期望关键词
- `max_duration_ms`：耗时上限

**不做 LLM 评委打分**（方案 C 被否），避免不稳定。

### 3. 执行与记录

- CLI：`python scripts/run_eval.py --set config/eval_set.json --tag v2`
- 每个 case 跑一次工作流，结果写 `quality.db`，`is_eval=1`、`config_hash` 带上 tag
- 输出对比：与另一个 tag 的结果并排显示通过率/耗时/成本差异

### 4. 与线上统计隔离

评测集任务 `is_eval=1`，不进 `version_stats()`（线上分组），
但可以用 `compare()` 对比两个评测 tag。

## 后果

**正面**：
- 改提示词/模型后一键回归，客观判断是否回退
- 测试集与成功标准都可自定义，无需改代码

**负面 / 风险**：
- 关键词匹配是字面检查，同义改写会漏判——这是刻意选择（确定性优先）
- 评测集质量取决于维护者；题目要覆盖代表性场景

## 重新评估触发条件

1. 关键词匹配误判率高 → 考虑引入语义相似度（但要评估评委稳定性）
2. 评测集长期不维护、通过率虚高 → 需要定期刷新题目机制
