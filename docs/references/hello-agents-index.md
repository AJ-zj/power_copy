"""Hello-Agents 教程参考索引。

教程仓库：https://github.com/datawhalechina/hello-agents.git
本地路径：D:\\桌面\\昆吾电力项目\\_refs\\hello-agents（已 clone，depth=1）

用途：遇到 Agent 开发问题时，先查这里的章节映射，再用
`python scripts/query_agents_ref.py <关键词>` 定位到原文。

注意：这是**项目内参考索引**，不是 DSH 全局 skill。
它只在本项目工作目录可用，不影响其它会话。
"""

# 我们项目遇到的问题 → 教程对应章节

## 一、决策边界：Workflow vs Agent

我们的疑问："哪些交给 LLM，哪些交给固定程序？"

- **第四章 智能体经典范式构建**（`docs/chapter4/`）
  - 4.2 ReAct —— 模型自主驱动工具，适合探索性任务
  - 4.3 Plan-and-Solve —— 先规划再执行，步骤相对固定
- **第七章 构建你的 Agent 框架**（`docs/chapter7/`）
  - 7.1 为何需要自建 Agent 框架 / 设计理念
  - 7.3 Message / Config / Agent 抽象基类

对应我们的实践：正式文案走固定流水线（Workflow），Playground 走 Agent 循环。

## 二、知识库检索 / RAG

我们的疑问："切块、召回、重排序怎么做？"

- **第八章 记忆与检索**（`docs/chapter8/`）
  - 8.1 记忆与 RAG 系统架构设计
  - 8.2 记忆系统：四种记忆类型、MemoryManager
  - 8.3 RAG 系统：知识检索增强 ← 重点

对应我们的实践：FTS5 trigram + BGE 向量 + RRF 融合。

## 三、上下文管理（token 膨胀）

我们踩过的坑："Agent 循环 6 轮把输入推到 2.9 万 token。"

- **第九章 上下文工程**（`docs/chapter9/`）
  - 9.2 有效上下文的"解剖学"
  - 9.2.2 上下文检索与智能体式搜索
  - 9.2.3 面向长时程任务的上下文工程
  - 9.3 ContextBuilder / GSSC 流水线 ← 重点
  - 9.4 NoteTool：结构化笔记

## 四、评估与测试集

我们刚做的："固定评测集 + 自定义成功标准 + 版本对比。"

- **第十二章 智能体性能评估**（`docs/chapter12/`）
  - 12.1 智能体评估基础 / HelloAgents 评估体系设计
  - 12.2 BFCL：工具调用能力评估
  - 12.3 GAIA：通用 AI 助手能力评估
  - 12.4 数据生成质量评估

对应我们的实践：`config/eval_set.json` + `scripts/run_eval.py`。

## 五、深度研究智能体

我们的研究阶段（拆问题→检索→提事实→核验）：

- **第十四章 自动化深度研究智能体**（`docs/chapter14/`）
  - 14.1 项目概述与架构设计
  - 14.2 TODO 驱动的研究范式 / 三阶段研究流程 ← 重点

## 六、其它章节速查

| 章节 | 主题 | 何时查 |
|---|---|---|
| 第一章 | 初识智能体 | 面试讲概念 |
| 第二章 | 智能体发展史 | 面试讲背景 |
| 第三章 | 大语言模型基础 | 模型原理疑问 |
| 第五章 | 低代码平台搭建 | 对比我们自建的取舍 |
| 第六章 | 框架开发实践 | AgentScope / AutoGen 用法 |
| 第十章 | 智能体通信协议 | MCP / A2A |
| 第十一章 | Agentic-RL | 强化学习方向 |
| 第十三章 | 智能旅行助手 | 综合案例参考 |
| 第十五章 | 构建赛博小镇 | 多智能体案例 |
| 第十六章 | 毕业设计 | 已完成项目参考 |

## 怎么查原文

```bash
# 按关键词搜教程（返回文件名 + 行号 + 上下文）
python scripts/query_agents_ref.py "RRF"
python scripts/query_agents_ref.py "上下文工程"
python scripts/query_agents_ref.py "评估基准"

# 限定章节
python scripts/query_agents_ref.py "ReAct" --chapter 4
```

## 维护说明

- 教程仓库是 clone 的，如需更新：`git -C _refs/hello-agents pull`
- `_refs/` 目录不进项目 Git（体积大，且是外部资料）
- 本索引文件进 Git，作为团队共享的知识地图
