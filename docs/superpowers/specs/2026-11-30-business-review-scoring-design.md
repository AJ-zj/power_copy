# 业务评分回填 —— 设计（待批准）

日期：2026-11-30
状态：待批准

## 要做什么

让业务人员的打分进入系统，并能在版本对比时和机器指标并排看。

现有问题：`docs/review/业务验证评审包-2026-11-29.docx` 里的评分是打印勾选框
`☐5 ☐4 ☐3 ☐2 ☐1`，系统读不到；`review_logs` 只有通过/驳回动作，没有分数。

## 目标

1. 业务人员能在系统里给文案打分（3 维度 + 否决项）
2. 分数绑定 `article_id`；有 `config_hash` 的文章同时绑定版本
3. 版本对比时能显示"业务评分：v1 3.6 / v2 4.2"

## 非目标

- 不解析 Word 勾选框（脆弱，且可能是纸质手勾）
- 不让 LLM 当评委（不稳定）
- 不改 `review_logs`（人工审核动作 ≠ 业务质量评分）
- 不给老文章补造 `config_hash`（它们生成时还没有版本标识）

## 关键约束

**评审包里的 3 篇文章没有 `config_hash`**（生成于版本标识功能之前）。
所以：这 3 篇可以打分，但不能进版本对比。设计必须允许 `config_hash` 为空。

## 数据模型

新表 `business_reviews`（存 `storage/quality.db`，与 `generation_metrics` 同库）：

> 存储位置在实现规划时修正：原设想放 `content.db`，但 `config_hash`
> 在 `quality.db.generation_metrics` 里，且该表已有 `article_id` 列。
> 同库可用 `SELECT config_hash FROM generation_metrics WHERE article_id=?`
> 一步解析版本，避免跨库查询。业务评分本质是指标而非内容，放指标库更合适。

| 字段 | 说明 |
|---|---|
| `review_id` | 主键 |
| `article_id` | 绑定文章 |
| `config_hash` | 可空；有则绑定版本 |
| `reviewer` | 打分人 |
| `fact_score` | 事实准确性 1-5 |
| `evidence_score` | 证据支持性 1-5 |
| `readability_score` | 可读性 1-5 |
| `weighted_score` | = fact*0.3 + evidence*0.3 + readability*0.4 |
| `veto` | 是否命中否决项 |
| `veto_reason` | 否决原因 |
| `note` | 备注 |
| `created_at` / `updated_at` | 时间 |

同一文章同一打分人重复提交 → 更新，不重复插入。

## API

- `POST /api/workbench/articles/{article_id}/business-review` —— 提交/更新打分
- `GET /api/workbench/articles/{article_id}/business-review` —— 查某篇的打分
- `GET /api/workbench/admin/business-reviews` —— 列表（供版本对比取数）

## 前端

**文案库页面**（`/content/library`）每篇加一个「业务评分」按钮，点开表单：

```
事实准确性   ☐5 ☐4 ☐3 ☐2 ☐1
证据支持性   ☐5 ☐4 ☐3 ☐2 ☐1
可读性       ☐5 ☐4 ☐3 ☐2 ☐1
否决项       ☐ 无  ☐ 政策名称错误 ☐ 条款/数字编造 ☐ 无中生有
打分人       ________
备注         ________
                    [保存]
```

**版本对比页**：对比表增加一行「业务评分」，显示 A/B 各自的加权分和差异；
无版本标签的文章不进对比，但在评分列表里可见。

## 验证标准

1. 给一篇文案打分 → 库里有记录，加权分计算正确
2. 重复打分 → 更新而非重复
3. 命中否决项 → 标记为不合格
4. 有哈希的文章 → 版本对比页显示业务评分
5. 全量回归通过

## 取舍记录

| 选择 | 理由 |
|---|---|
| 用方案 A（系统内打分）而非 Excel 导入 | 直接进系统、能和版本绑定，无中间环节；Word 评审包保留作视觉材料 |
| 3 维度沿用评审包 | 和老板看到的表一致，不用解释两套标准 |
| 否决项单独存 | 命中即不可用，不能被加权分掩盖 |
| `config_hash` 可空 | 老文章没有哈希是事实，不造假 |
