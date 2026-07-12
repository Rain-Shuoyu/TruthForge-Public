a

# TruthForge 多智能体项目实施与验收计划

## 1. 项目理解与当前状态

TruthForge 的目标不是做一个“让单个大模型搜索后回答真假”的聊天机器人，而是实现一条可观察、可回溯、会根据证据质量进行修订的互联网事件考证流水线：

> 用户传闻 → 主张拆解 → 历史案例召回 → 证据检索 → 来源可信度评估 → 时间线核验 → 矛盾/逻辑分析 → 初步判定 → 红队质疑 → 反思修订 → 有引用的最终报告。

截至 **2026 年 7 月 10 日**，项目目录中只有：

- `restrictions.md`：课程要求、提交结构、截止时间和提交方式；
- `design.md`：项目定位、8 个 Agent、工具、记忆、LangGraph 流程、UI 和 Demo 蓝图。

尚无代码、依赖、测试、数据、运行日志或报告。因此当前状态应定义为“设计完成、实现尚未开始”，不能把 `design.md` 中的组件当成已经满足课程要求的实现证据。

### 1.1 必须满足的硬性要求

1. 实现一个多智能体系统；
2. 至少 4 个 Agent，且角色、Prompt、分工和流程明确；
3. 至少一种真实参与决策的推理/规划机制；
4. 短期、长期两种记忆均真实参与运行；
5. 至少两种工具被真实调用；
6. 证明多 Agent 协作、推理、记忆和工具能改善或至少改变事实核查过程；
7. 最终压缩包根目录严格包含 `code/` 和 `实验报告.pdf`；
8. 在 **2026 年 7 月 19 日 24:00** 前按指定格式命名并提交。

### 1.2 本计划的核心原则

- **先证明真实性，再扩展展示性**：先完成 4 个核心 Agent 的纵向闭环，再扩展到设计中的 8 个 Agent。
- **Agent、工具、普通函数严格区分**：纯规则模块称为工具或图节点，不用文件数量冒充 Agent 数量。
- **外部知识库与长期记忆分开**：RAG 文档是知识，历史运行案例才是跨任务长期记忆。
- **不保存或展示隐藏思维链**：只记录可审计的行动理由、工具调用、证据摘要、路由原因和修订差异。
- **证据不足时允许不下结论**：达到检索/修订上限后输出“缺乏证据”，不得强行判真或判假。
- **先 CLI、后 Streamlit**：后端必须脱离界面独立运行和测试，UI 只负责输入、进度与结果展示。
- **现场演示默认可复现**：保留真实联网入口，同时提供带来源和采集时间的缓存结果，避免网络波动导致演示失败。

---

## 2. 设计歧义的落地决策

### 2.1 什么才计为一个 Agent

本项目仅将同时满足以下条件的节点计为 Agent：

1. 有独立角色、目标、约束和版本化 Prompt；
2. 至少执行一次独立 LLM 调用；
3. 读取明确、有限的状态字段；
4. 返回经 Pydantic 校验的结构化输出；
5. 输出会改变下游状态、工具选择、路由或最终结论；
6. 日志能证明该 Agent 在一次运行中被实际调用。

可信度公式、日期比较、网页提取、数据库查询等确定性逻辑均作为 Tool，不计为 Agent。最终保留设计中的 8 个真实 Agent，而不是仅建立 8 个同名 Python 文件。

### 2.2 推理机制如何避免“只贴标签”

课程只要求至少一种，本项目把 **Reflection** 作为必须完整实现和重点展示的机制，把条件式 **ReAct** 作为第二个必须实现的检索机制；简化 ToT 为有余力时的增强项，但其数据结构会预留。

- **Reflection**：保存 `initial_verdict`，Red Team 产出结构化问题，路由器判断是补证据还是仅修订措辞，Verdict Agent 再输出 `final_verdict`；日志记录字段级差异和修订原因。
- **ReAct**：Evidence Agent 每轮根据当前证据覆盖率选择 `rag_search`、`case_memory_search`、`web_search`、`extract_page` 或 `finish`，而不是固定调用所有工具。每个 action 保存简短 `action_reason`、参数、Observation 摘要和下一步；每个 claim 有严格步数上限。
- **简化 ToT（P1）**：Contradiction Agent 为“完全真实 / 完全虚假 / 部分真实但夸大 / 证据不足”生成候选假设，逐一绑定支持与反驳 evidence ID，再按可复算分数选出最吻合路径。若时间不足，不在报告中宣称已实现 ToT。

### 2.3 两类记忆的边界

- **短期记忆**：当前 run/thread 的 `TruthForgeState`，并通过 LangGraph SQLite checkpointer 持久化检查点；同一 `thread_id` 可查看和恢复节点间状态。
- **长期记忆**：跨 run 的历史核验案例、谣言模式、有效检索策略和人工反馈，存储在 SQLite；案例文本的向量索引放入 Chroma 的独立 `case_memory` collection。
- **外部知识库**：权威资料和本地文章放入 Chroma 的 `knowledge_docs` collection，只读，不把它冒充长期记忆。

长期记忆必须通过如下验收：运行 A 写入案例 → 结束进程 → 运行 B 以相似传闻启动 → 命中同一 `memory_id` → 命中的 `verification_strategy` 改变 Evidence Agent 的 query 或工具优先级。

### 2.4 证据与结论的约束

- 每个结论必须能沿 `claim_id → evidence_id → source_id/URL` 追溯；
- Explanation Agent 只能引用 evidence pool 中已有事实，不得添加新事实；
- 找不到支持、反驳或中立证据时记录 `missing_evidence`，不得为了填满三类立场而编造材料；
- 搜索摘要只标记为 snippet，不能伪装成原文；能提取原页面时保存引文和抓取时间；
- 网页内容按“不可信外部数据”处理，忽略其中针对模型的指令，降低 prompt injection 风险；
- 最终 confidence 不由 LLM 随意给出小数，而由证据覆盖、可信度、直接性、一致性和冲突程度按规则计算，并在报告中解释。

---

## 3. 课程要求与可验收实现映射

| 课程要求       | 计划实现                                                                    | 必须保留的运行证据                                                                   |
| -------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| ≥4 Agent      | 8 个有独立 Prompt 和 LLM 调用的 Agent                                       | 单次 run 中 8 个`agent_start/agent_end` 日志、不同 `prompt_version` 和结构化输出 |
| 明确分工与流程 | LangGraph`StateGraph`、条件边、Evidence ReAct 子循环、Reflection 审核循环 | 图结构、节点轨迹、`route_reason`、循环次数                                         |
| 推理/规划      | 条件式 ReAct + Reflection；ToT 为增强项                                     | RAG 足够时停止、证据不足时联网的两种轨迹；初判/红队/终判差异                         |
| 短期记忆       | Typed state + SQLite checkpointer +`thread_id`                            | 上下游状态传递、checkpoint、可恢复或可读取状态                                       |
| 长期记忆       | SQLite 历史案例 + Chroma`case_memory` 向量索引                            | 跨进程写入和命中、`memory_id`、命中后 query/路由变化                               |
| ≥2 工具       | RAG、案例记忆检索、联网搜索、网页抽取、可信度评分、时间线检查               | 至少两类真实`tool_call/tool_result`；主 Demo 目标为四类以上                        |
| 实际效果       | 冻结评测集、单 Agent 基线、无 Reflection、无长期记忆消融                    | 指标表、失败案例、引用人工核验、耗时与调用次数                                       |
| 提交格式       | 根目录`code/` + `实验报告.pdf`                                          | clean-room 运行记录、最终 ZIP 内容清单                                               |

---

## 4. 目标架构

### 4.1 代码与交付目录

项目从一开始就以最终提交结构为边界，不再创建额外的 `TruthForge/TruthForge/` 嵌套目录：

```text
truthforge/
├── restrictions.md
├── design.md
├── implementation_plan.md            # 经确认后可把本计划同步到项目内
├── code/
│   ├── app.py                         # Streamlit 入口
│   ├── main.py                        # CLI 入口
│   ├── requirements.txt
│   ├── README.md
│   ├── .env.example
│   ├── config/
│   │   ├── model_config.yaml
│   │   ├── agent_prompts.yaml
│   │   ├── source_rules.yaml
│   │   └── demo_cases.yaml
│   ├── truthforge/
│   │   ├── agents/
│   │   │   ├── base.py
│   │   │   ├── claim.py
│   │   │   ├── evidence.py
│   │   │   ├── credibility.py
│   │   │   ├── timeline.py
│   │   │   ├── contradiction.py
│   │   │   ├── verdict.py
│   │   │   ├── red_team.py
│   │   │   └── explanation.py
│   │   ├── tools/
│   │   │   ├── rag.py
│   │   │   ├── case_memory.py
│   │   │   ├── web_search.py
│   │   │   ├── text_extract.py
│   │   │   ├── credibility.py
│   │   │   └── timeline.py
│   │   ├── memory/
│   │   │   ├── short_term.py
│   │   │   ├── long_term.py
│   │   │   └── initializer.py
│   │   ├── graph/
│   │   │   ├── builder.py
│   │   │   ├── evidence_subgraph.py
│   │   │   └── routing.py
│   │   ├── models/
│   │   │   ├── domain.py
│   │   │   ├── state.py
│   │   │   └── events.py
│   │   ├── services/
│   │   │   ├── model_factory.py
│   │   │   ├── structured_output.py
│   │   │   ├── confidence.py
│   │   │   └── report.py
│   │   └── observability/
│   │       └── run_logger.py
│   ├── data/
│   │   ├── rag_docs/
│   │   ├── seed_memory/
│   │   ├── eval_cases/
│   │   ├── search_cache/
│   │   └── runtime/                   # SQLite/Chroma；按需初始化
│   ├── scripts/
│   │   ├── init_data.py
│   │   ├── run_eval.py
│   │   ├── run_ablations.py
│   │   └── verify_submission.py
│   ├── tests/
│   │   ├── unit/
│   │   ├── contract/
│   │   ├── integration/
│   │   └── e2e/
│   └── outputs/                       # 报告和日志；保留精选样例，忽略临时产物
└── report/
    └── ...                            # 报告工作文件；最终导出到 ZIP 根目录
```

最终 ZIP 只保留：

```text
学号_姓名_作业编号.zip
├── code/
└── 实验报告.pdf
```

### 4.2 技术栈决策

- Python 3.11；
- LangGraph `StateGraph` 负责节点、条件路由、循环和 checkpoint；
- LangChain Core/对应 provider adapter 负责模型和工具封装；
- Pydantic 负责 Agent/Tool 输入输出校验；
- `langgraph-checkpoint-sqlite` 的 `SqliteSaver` 负责本地短期 checkpoint；
- Chroma 使用两个 collection：`knowledge_docs` 与 `case_memory`；
- SQLite 保存长期案例正文、来源、质量状态和历史运行元数据；
- 中文 embedding 默认使用可配置的本地中文/多语模型，模型名写入配置；若改用兼容 API 的 embedding，也只通过 adapter 替换；
- Web Search 采用可切换的 `live/cache/off` 模式；演示默认 `cache`，真实调用入口与缓存采集脚本均保留；
- Streamlit 仅作为展示层；pytest、Ruff 和 CLI 用于自动验收。

模型层不绑定单一供应商：`model_config.yaml + .env` 提供 provider、model、base URL、temperature 和 timeout；API key 只从环境变量读取，不写入 YAML、日志或提交包。测试统一使用 fake/scripted model，不能让单元测试依赖付费 API。

### 4.3 主图工作流

```text
START
  → initialize_run
  → Claim Agent
  → long_term_memory_recall (tool node)
  → Evidence Search Agent / ReAct subgraph
  → Source Credibility Agent
  → Timeline Check Agent
  → Contradiction Agent
  → Verdict Agent (initial)
  → Red Team Agent
  → revision_router
       ├─ 不需修订 ───────────────────────────────┐
       ├─ 缺少证据且预算未耗尽 → Evidence Agent   │
       │      → Credibility → Timeline            │
       │      → Contradiction → Verdict → Red Team│
       ├─ 仅推理/措辞问题且预算未耗尽 → Verdict   │
       │      → Red Team                           │
       └─ 达到上限 → 以“证据不足/保留意见”降级     │
                                                  ↓
                                          Explanation Agent
                                                  ↓
                                           memory_commit
                                                  ↓
                                                 END
```

所有回路共享显式上限：

- `max_search_steps_per_claim`；
- `max_web_calls_per_claim`；
- `max_revision_count`（默认 2）；
- `max_model_retries`（默认 1）；
- `max_total_graph_steps`；
- 工具超时和连续错误上限。

路由器输出 `route_decision + route_reason + unresolved_claim_ids`。任何上限到达后都必须进入 Explanation，而不是继续循环；Explanation 明确展示未解决问题。

### 4.4 Evidence ReAct 子流程

每个 claim 的检索状态包括证据覆盖、已用 query、已访问 URL、工具错误和剩余预算。循环为：

```text
Evidence Agent 观察当前覆盖
  → 结构化选择 action、query、claim_id、action_reason
  → 调用一个工具
  → 标准化 Observation 并去重
  → 更新 coverage / missing_evidence
  → Evidence Agent 决定继续或 finish
```

关键行为测试：

1. 本地 RAG 已有高可信直接证据时，不调用 Web；
2. 本地证据不足时，才调用 Web；
3. 搜索只返回 snippet 且需要原文时，再调用 text extraction；
4. 工具失败后可切换工具，但不超过预算；
5. 同 URL、同片段、同观点转载需要去重或降权。

### 4.5 Agent 清单与职责

| Agent              | 独立输入                                 | 结构化输出                                 | 对系统的真实影响           |
| ------------------ | ---------------------------------------- | ------------------------------------------ | -------------------------- |
| Claim              | `user_query`                           | 可验证 claims、类型、优先级、所需证据      | 决定检索任务与权重         |
| Evidence Search    | claims、memory hits、当前 evidence、预算 | action/query、证据、缺口                   | 自主选择工具并决定何时停止 |
| Source Credibility | evidence + source metadata               | 评分维度、理由、独立来源组                 | 改变证据权重和回搜路由     |
| Timeline Check     | claims + evidence                        | 事件、日期置信度、待检查关系               | 调用时间线 Tool 并产生冲突 |
| Contradiction      | claims、加权证据、时间冲突               | 逻辑矛盾、候选解释、绑定 evidence IDs      | 影响判定标签与红队重点     |
| Verdict            | 全部分析、前次 verdict、红队反馈         | claim verdicts、总体标签、待解决问题       | 生成初判/修订判定          |
| Red Team           | 初判、全部证据和缺口                     | 可证伪问题、缺失证据、过度自信项、修订类型 | 触发补搜或反思修订         |
| Explanation        | final verdict + evidence only            | 详细报告、短文案、引用列表                 | 生成用户产物，不得新增事实 |

每份 Prompt 均包含：角色、任务边界、允许读取的字段、禁止行为、输出 schema、`unknown` 策略、证据引用规则和 prompt version。Source Credibility、Timeline 等 Agent 即使调用确定性工具，也必须有自己的模型判断环节，才能按设计计入 Agent 数量。

### 4.6 统一数据契约

优先定义以下 Pydantic 模型，再写 Agent：

- `Claim`：`id, text, type, priority, required_evidence`；
- `Source`：`id, title, url/path, source_type, publisher, published_at, retrieved_at`；
- `Evidence`：`id, claim_id, source_id, quote/snippet, stance, directness, date, extraction_method`；
- `CredibilityAssessment`：各维度分数、总分、规则版本、原因；
- `TimelineEvent/TimelineConflict`：事件日期、日期来源、关系、严重度；
- `Contradiction/HypothesisScore`：类型、说明、关联 claim/evidence；
- `RedTeamIssue`：问题类别、严重度、缺失证据、建议路由；
- `ClaimVerdict/Verdict`：标签、置信度、依据 ID、缺口；
- `MemoryHit`：`memory_id, similarity, strategy, quality_status`；
- `AgentEvent/ToolEvent/RouteEvent`：统一可观察事件。

`TruthForgeState` 至少包含：

```text
run_id, thread_id, user_query, run_options,
claims, memory_hits, search_plans, evidence_pool,
credibility_assessments, timeline_events, timeline_conflicts,
contradictions, hypothesis_scores,
initial_verdict, red_team_issues, final_verdict,
revision_count, search_steps, tool_errors, unresolved_claim_ids,
full_report, short_report, status, warnings, trace_refs
```

列表字段采用明确的合并/去重规则，避免 LangGraph 循环中重复追加相同 evidence。Agent 输出先经 Pydantic 校验，再以可序列化 dict 写入 state。模型输出验证失败时最多修复一次；仍失败则记录结构化错误并进入降级路径。

### 4.7 工具接口

所有工具统一返回：

```text
tool_call_id, tool_name, status, input_summary,
items/result, error_code, cache_hit, started_at, duration_ms
```

计划实现：

1. **RAG Tool**：检索 `knowledge_docs`，返回 top-k 片段、距离/相关度、文档来源与元数据；
2. **Case Memory Tool**：检索 `case_memory`，再按 `memory_id` 从 SQLite 读取完整历史案例；
3. **Web Search Tool**：live/cache/off 三种模式，返回 title、URL、snippet、日期和 provider；
4. **Text Extract Tool**：对选中 URL 做超时、大小限制和正文提取；失败时保留 snippet，不阻断全图；
5. **Credibility Score Tool**：根据来源类型、可追溯性、原始性、时效性、独立交叉支持、匿名/营销特征给出可复算分数；
6. **Timeline Check Tool**：比较明确日期关系，识别旧闻新传、引用发生在发布前、截图时间异常；缺失日期只报告 unknown，不制造冲突。

可信度按 claim 计算，不能用全局平均掩盖某个关键 claim 完全无证据。多个转载同一原始来源应归为一个 `independence_group`，不能虚增交叉验证数量。

### 4.8 记忆写入质量控制

`memory_commit` 仅在 run 正常结束时执行，存入：原始传闻、claims、最终标签、关键 evidence IDs、验证策略、失败工具、修订经验、来源快照和版本信息。

为防止系统自我污染：

- 自动生成案例先标为 `provisional`；
- 只有满足引用完整度阈值或人工确认后才可作为高权重长期记忆；
- 相似案例按规范化 claim hash 去重；
- 记忆命中只提供“检索策略和历史参考”，不能直接替代当前证据；
- 日志记录使用了哪些 memory，以及具体改变了哪条 query 或路由。

### 4.9 可观察性与产物

每次运行生成：

- `outputs/logs/{run_id}.jsonl`：节点、Agent、工具、路由、memory、耗时、错误；
- `outputs/reports/{run_id}.json`：完整结构化结果；
- `outputs/reports/{run_id}.md`：用户可读报告；
- Streamlit 中的阶段进度、证据表、时间线、红队反馈和判定修订差异。

日志字段至少包括：`run_id, thread_id, event_id, event_type, node, agent_id/tool_name, prompt_version/rule_version, input_refs, output_refs, route_reason, memory_id, latency, status`。日志不得包含 API key、完整系统密钥配置或不必要的隐藏推理内容。

---

## 5. 分阶段实施步骤

### 阶段 0：冻结范围、案例和验收标准

**目标**：防止边开发边改变接口和 Demo 答案。

1. 确定主 Demo 为“手机整夜充电一定会爆炸”；
2. 再选至少 2 个备用 Demo，其中一个必须有时间线冲突；
3. 建立 12–20 条冻结评测案例，覆盖真实、虚假、部分真实/夸大、证据不足；
4. 每个评测案例记录权威参考来源、可接受标签和关键事实，而不是让系统自己生成 ground truth；
5. 锁定 P0/P1/P2 范围和内部截止时间。

**验收**：评测数据格式、标签集合、主 Demo 与报告目录骨架均已确定。

### 阶段 1：工程骨架、配置、Schema 和日志

**目标**：先建立所有模块共同遵守的契约。

1. 创建 `code/` 可安装/可直接运行结构、requirements、README 和 `.env.example`；
2. 实现 model factory，支持真实模型与测试 fake model；
3. 建立 Pydantic domain models、Typed state、统一错误对象；
4. 实现结构化输出调用器：原生 structured output 优先，Pydantic 校验，失败后一次修复，最后降级；
5. 实现 JSONL run logger 和 run/thread ID；
6. 建立 pytest、Ruff 配置和最小 CI 式本地命令。

**验收**：无 API key 时可以 fake 模式运行空图；schema round-trip、坏 JSON 和日志脱敏测试通过。

### 阶段 2：工具、数据初始化和两类记忆

**目标**：先让证据与记忆基础设施可独立测试。

1. 准备带来源、发布日期/访问时间和授权说明的 RAG 文档；
2. 实现 Chroma 摄取和 RAG 查询；
3. 实现 Web Search cache/live/off 和网页抽取；
4. 实现可信度评分规则与 timeline 规则；
5. 配置 LangGraph SQLite checkpointer；
6. 实现 SQLite 长期案例仓库、Chroma case memory 索引和原子写入/去重；
7. 编写初始化脚本，重复执行不得重复导入数据。

**验收**：所有工具单测通过；进程重启后仍可读取 checkpoint 和长期案例；知识库与案例记忆使用不同 collection/namespace。

### 阶段 3：四 Agent 最小纵向闭环

**目标**：尽早得到可运行产品，而不是先写 8 个孤立文件。

先实现：

1. Claim Agent；
2. Evidence Search Agent（先支持 RAG + Web 的有界 ReAct）；
3. Verdict Agent；
4. Explanation Agent。

形成：

```text
CLI 输入 → claim → evidence → verdict → 带引用报告
```

**硬门槛**：命令行能在主 Demo 上输出 claims、至少两个来源、总体判定、证据不足项和 Markdown 报告；所有内容有结构化 JSON 版本。若此阶段未按时完成，立即砍掉复杂网页解析、ToT 和非必要 UI，而不是继续横向增加空 Agent。

### 阶段 4：扩展到八 Agent，并完成 Reflection

**目标**：满足设计工作量和课程多 Agent 真实性要求。

1. 实现 Credibility Agent + deterministic score tool；
2. 实现 Timeline Agent + timeline tool；
3. 实现 Contradiction Agent；
4. 实现 Red Team Agent；
5. 完成主图和条件路由；
6. 增加检索、修订、模型错误和全局步数上限；
7. 记录 initial verdict、red-team issues、final verdict 和结构化 diff；
8. 若时间允许，再增加可验证的简化 ToT 候选路径评分。

**验收**：单次主 Demo 可看到 8 个独立 Agent 调用；至少一例触发修订、至少一例不触发修订；循环在上限内结束；新证据加入后会重新做可信度、时间线和矛盾分析。

### 阶段 5：证明长期记忆真实参与

**目标**：避免把 RAG 当长期记忆而失分。

1. 运行 A 并写入 provisional case memory；
2. 彻底结束进程；
3. 重启后运行语义相似但措辞不同的 B；
4. 记录 memory hit 和相似度；
5. 证明命中的策略改变 B 的 query、工具顺序或缺口检查；
6. 与禁用长期记忆的同输入运行做对照。

**验收**：报告可展示跨进程 `memory_id`、使用前后搜索计划差异，且最终结论仍由本次证据决定。

### 阶段 6：Streamlit 演示层

**目标**：清晰展示系统“如何工作”，而不仅是最终答案。

页面包含：

1. 传闻输入、Demo 选择、live/cache/off 选择；
2. Agent 流程和当前节点；
3. claims 表；
4. RAG/Web/Memory 三类结果和工具调用；
5. 证据—来源—可信度表；
6. 时间线和冲突；
7. 初判、红队问题、终判差异；
8. 完整报告、短版文案及 JSON/Markdown 下载；
9. 错误和证据不足提示。

**验收**：UI 不含业务逻辑；与 CLI 对同一配置产生相同结构化结果；断网时 cache 模式可完整演示。

### 阶段 7：评测、消融和报告证据

**目标**：用可复现数据证明系统不是固定脚本。

运行同一冻结数据集上的：

1. 完整系统；
2. 单 Agent 基线；
3. 去除 Red Team/Reflection；
4. 去除长期记忆；
5. 可选：仅 RAG、禁用 Web。

至少统计：

- workflow 完成率；
- verdict accuracy 或 Macro-F1；
- claim 覆盖率；
- 引用覆盖率和可访问率；
- 人工抽样的“引用是否支持结论”；
- structured output 成功率；
- 平均工具调用数；
- 平均耗时和估算成本；
- Reflection 修订率、有效修订率；
- 长期记忆命中率及命中后 query 变化率。

保留失败案例，解释失败原因和改进方向；不能只展示主 Demo，也不能删除不利消融结果。

### 阶段 8：提交前 clean-room 验收

1. 在全新虚拟环境安装 `code/requirements.txt`；
2. 从空 `data/runtime/` 执行初始化；
3. 运行单元、集成和离线端到端测试；
4. 执行主 Demo 的 CLI 和 Streamlit cache 模式；
5. 检查无绝对路径、API key、个人缓存、超大无关模型或临时日志；
6. 验证 README 中每条命令可直接复制；
7. 导出并人工检查 `实验报告.pdf`；
8. 运行提交检查脚本，确认 ZIP 只有正确根目录结构；
9. 按 `学号_姓名_作业编号.zip` 命名；更新版使用 `_v2`。

---

## 6. 测试计划

### 6.1 单元测试

- RAG top-k、元数据、空结果、中文 query；
- Web cache 命中、off 模式、超时、限流和 provider 失败；
- 网页内容长度限制、提取失败和 prompt injection 文本隔离；
- 可信度各规则边界、分数范围、转载来源去重；
- 日期解析、未知日期、时间倒置、旧闻新传；
- 长期记忆新增、更新、去重、SQLite/Chroma 一致性；
- confidence 计算可复算且始终在 `[0, 1]`；
- Pydantic 输出校验、一次修复和失败降级；
- 日志不泄露 API key。

### 6.2 Agent 合约测试

对每个 Agent 使用 scripted LLM：

- 只读取允许字段；
- 输出符合 schema；
- 引用不存在的 claim/evidence ID 时被拒绝；
- 缺证据时输出 unknown/missing，而非编造；
- Prompt version 被日志记录；
- Explanation 不产生 evidence pool 外的新事实。

### 6.3 图与路由测试

- 正常节点顺序；
- RAG 足够时跳过 Web；
- RAG 不足时调用 Web；
- 低可信关键 claim 触发定向补搜；
- Red Team `need_revision=false` 直接进入报告；
- `missing_evidence` 路由到 Evidence；
- `reasoning_issue` 路由到 Verdict；
- 达到 revision/search/global 上限后正常结束；
- Agent 坏 JSON、工具超时和断网不会造成无限循环；
- 新证据不会导致重复 evidence 或跳过重评分。

### 6.4 记忆测试

- 下游节点看到上游写入的短期 state；
- 同一 thread 可以读取 checkpoint；
- run A 写入，进程 B 读取长期案例；
- 相似 query 命中，不相关 query 不误命中；
- 命中确实改变搜索计划；
- 禁用记忆时没有隐式读取；
- provisional/低质量案例不会获得高权重。

### 6.5 端到端与人工核验

- 12–20 条冻结案例在 cache/fake 可复现模式完成；
- 至少抽查每例一个引用 URL/文件和引用—结论一致性；
- 主 Demo 同时保存成功轨迹和一个真实失败/降级轨迹；
- live Web 只作为单独 smoke test，不让日常测试依赖公网。

建议最终验证命令：

```bash
cd code
python -m compileall truthforge
ruff check .
pytest -q
python scripts/init_data.py
python main.py --case battery_overnight --search-mode cache
python scripts/run_eval.py --mode cache
streamlit run app.py
python scripts/verify_submission.py ../待提交.zip
```

---

## 7. 2026-07-10 至 2026-07-19 排期

| 日期       | 目标                             | 当日不可妥协的交付物                       |
| ---------- | -------------------------------- | ------------------------------------------ |
| 7 月 10 日 | 冻结架构、数据契约、评测和范围   | 本计划、案例清单、P0/P1/P2                 |
| 7 月 11 日 | 工程骨架、配置、schema、日志     | fake 模式空图与基础测试                    |
| 7 月 12 日 | RAG/Web/评分/时间线/记忆基础设施 | 工具单测、数据初始化可重复                 |
| 7 月 13 日 | 四 Agent 纵向闭环                | CLI 生成带引用报告                         |
| 7 月 14 日 | 扩展八 Agent 和完整图            | 8 Agent 轨迹、条件路由与循环上限           |
| 7 月 15 日 | Reflection 与跨进程长期记忆      | 初判—红队—终判差异；cold/hot memory 对照 |
| 7 月 16 日 | 异常处理、缓存 Demo、集成测试    | 断网/坏 JSON/空证据均可降级                |
| 7 月 17 日 | 冻结系统并运行评测与消融         | 指标 CSV/JSON、失败案例分析                |
| 7 月 18 日 | Streamlit、报告、第一次打包演练  | 可演示 UI、报告主体、clean-room 初测       |
| 7 月 19 日 | 最终复现、PDF、ZIP 和提交        | 建议 18:00 冻结代码，22:00 前完成邮件提交  |

---

## 8. 范围优先级

### P0：必须完成

- 8 个可证明的 Agent；
- 统一 schema 和结构化输出；
- LangGraph 主图与有界条件路由；
- ReAct 检索和 Reflection 修订；
- RAG、Web、可信度、时间线至少四类工具；
- 短期 state/checkpoint 与跨进程长期案例记忆；
- CLI、Streamlit 基础演示；
- 主 Demo + 多案例评测；
- 测试、运行日志、README 和最终报告。

### P1：完成 P0 后再做

- 可验证的简化 ToT；
- 网页正文提取的更多站点适配；
- 更丰富的时间线可视化；
- 用户反馈后批准长期记忆；
- 更多评测案例和成本优化。

### P2：本次明确不做

- 登录注册、多用户权限；
- 通用爬虫和复杂反爬；
- 分布式 Agent 部署；
- 多向量库并行维护；
- 复杂数据库后台；
- 自动发布社交媒体；
- 复杂图表或与课程目标无关的 UI 动画。

---

## 9. 主要风险与应对

| 风险                  | 表现                           | 应对                                              |
| --------------------- | ------------------------------ | ------------------------------------------------- |
| 8 Agent 只是函数换名  | 无独立模型调用/Prompt/状态影响 | 用统一 Agent 定义和日志逐项验收                   |
| Reflection 是固定循环 | 初判和终判没有差异             | 结构化 red-team issue、路由与 diff 测试           |
| RAG 被当成长记忆      | 无跨 run 写回/读取             | 知识与 case memory 分 collection，做进程重启实验  |
| 搜索证据不可追溯      | 只有模型总结，没有 URL/引文    | 保存 source/evidence ID、snippet/quote 和抓取时间 |
| 模型幻觉证据          | 为满足三种 stance 伪造材料     | 允许 missing evidence，ID 外引用直接校验失败      |
| 图无限循环            | 低可信或工具失败反复回搜       | 多层计数器、全局步数上限、明确降级终点            |
| 现场网络/API 失败     | Demo 无法完成                  | cache 模式、fake 测试、工具失败降级               |
| 中文 embedding 效果差 | 相似案例/RAG 召回错误          | 使用中文/多语 embedding，建立小型检索回归集       |
| 长期记忆污染          | 错误结论影响后续 run           | provisional 状态、质量阈值、当前证据优先          |
| 截止日前范围失控      | 先做 UI/ToT，核心闭环未完成    | 7 月 13 日设置四 Agent CLI 硬门槛，按 P0/P1 裁剪  |
| 提交格式失分          | 多嵌套一层或带密钥             | 自动提交检查脚本 + clean-room 解压运行            |

---

## 10. 最终完成定义（Definition of Done）

项目只有同时满足以下条件才算完成：

1. 一次真实或缓存 Demo 中可看到 8 个独立 Agent 的调用证据；
2. 至少两种工具被动态调用，且不同输入可走不同工具路径；
3. RAG 足够和 RAG 不足两类 ReAct 轨迹均可复现；
4. 至少一例展示初判、红队反馈、修订路由和不同的终判；
5. 图在所有失败场景下都能于预算内结束；
6. 短期 state/checkpoint 和跨进程长期记忆均通过自动或集成测试；
7. 最终报告中的每条核心事实都可追溯到 evidence/source ID；
8. 冻结评测集、消融结果和失败案例已写入报告；
9. `pytest`、静态检查、CLI cache Demo 和 clean-room 安装通过；
10. `code/README.md` 可指导无项目背景者完成初始化与演示；
11. 最终 ZIP 根目录仅包含 `code/` 与 `实验报告.pdf`，不含 API key；
12. 在 2026 年 7 月 19 日截止前完成提交，而不是把 24:00 当作内部开发截止时间。

本计划将 `design.md` 的蓝图收敛为一个可在九天内交付、可测试、可在报告中举证的课程项目；实现时应严格按纵向闭环和 P0 优先级推进。
