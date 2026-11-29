# ADR-010：结构化输出（Structured Outputs）

| 项 | 内容 |
|---|---|
| 状态 | Proposed |
| 日期 | 2026-11-29 |
| 决策者 | 本项目 |

## 背景

当前 LLM 输出采用「提示词要求 JSON → 模型自由生成 → 程序解析 → Pydantic 校验」模式。
生产实测中出现多次**字段名漂移**：

- 事实提取要求 `statement` + `evidence_ids`，模型实际返回 `fact` + `evidence_id`
- 导致 4 条合法事实被静默丢弃，主题"辅助服务"连续 3 次生成失败（`aborted`）
- 临时修复方式为字段兼容补丁，但同类问题在提示词变化时仍可能复发

实测（2026-11-29，易拓 AI 中转层）：

| 写法 | gpt-6-luna | gpt-5.5 |
|---|---|---|
| `response_format=json_object` | ❌ APIConnectionError | ❌ 502 |
| `response_format=json_schema` + `strict=true` | ✅ 正常，字段严格符合 schema | ✅ 正常 |
| 无 response_format | ✅ | ✅ |

结论：该平台**支持规范的结构化输出**，但不支持 `json_object` 模式。

## 备选方案

| 方案 | 优点 | 缺点 |
|---|---|---|
| A. 保持现状（提示词 + 兼容补丁） | 零改动 | 字段名漂移继续发生；每次都要补字段映射；不可根治 |
| B. 全量迁移 Structured Outputs | 服务端强制 schema，根治漂移 | 改动核心 LLM 层；部分模型/中转层可能不支持；复杂 schema 设计成本高 |
| C. 只在高漂移风险环节启用（事实提取、文案生成） | 精准解决痛点；改动可控 | 其它环节仍靠提示词；需保留降级路径 |

## 决策

**采用方案 C**：在 `invoke_structured()` 中支持 Structured Outputs，
先在**事实提取**环节启用（最高漂移风险、最结构化），验证稳定后再扩展到文案生成。

设计要点：

1. `invoke_structured(messages, schema, ..., strict_output: bool = False)`
   - 默认 False（向后兼容现有调用）
   - True 时从 Pydantic schema 生成 JSON Schema，传 `response_format`
2. **失败降级**：若平台返回不支持 Structured Outputs 的错误，自动回退到现有
   "提示词 + 解析" 模式，并记录警告
3. `json_schema` 模式实测在本平台可用，`json_object` 模式不可用——不使用后者
4. 保留格式重试与字段兼容补丁作为双重保险（删除补丁需等全量稳定后）

## 后果

**正面**：
- 模型端保证字段名与类型，根治 `fact`/`evidence_id` 漂移
- 减少格式重试与 token 浪费
- 提示词可以简化（不再依赖大段格式示例）

**负面 / 风险**：
- 仅支持 OpenAI 兼容且实现 `response_format` 的供应商；本项目当前平台支持
- 严格 schema 下模型无法输出 schema 外的字段（如 `exact_quote` 需显式声明）
- 需为每种 Pydantic 模型生成正确 JSON Schema（Pydantic V2 `model_json_schema()` 可用）

## 重新评估触发条件

1. 平台变更导致 `response_format=json_schema` 不可用
2. 需要接入不兼容 Structured Outputs 的模型（本地模型等）
3. 严格 schema 导致输出质量下降（需对比评估集）
4. 事实提取环节连续 10 次无漂移后，评估是否扩展至文案生成/审核环节
