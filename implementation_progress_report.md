
# TruthForge 当前实施进度与验收报告

> **报告时间**：2026 年 7 月 12 日
> **项目目录**：`TruthForge/code/`
> **当前版本状态**：离线演示、受控 6×4 消融与发布前自动验证已完成；当前版本的真实模型/联网 smoke evidence 仍待在冻结 commit 上重新采集。
> **最近基础提交**：`6a790b0 feat: initialize TruthForge multi-agent verifier`
> **说明**：本附录如实记录当前已经完成、已验证和仍待完成的工作；设计目标不等同于已实现功能。API Key、`.env` 与运行数据库均未纳入版本控制或本报告。

## A.1 完成度总览

| 维度                | 当前状态         | 完成度判断 | 说明                                                                            |
| ------------------- | ---------------- | ---------- | ------------------------------------------------------------------------------- |
| 项目工程骨架        | 已完成           | 完成       | 已建立最终提交所需的`code/` 目录、配置、脚本、测试和说明文档。                |
| 多 Agent 系统       | 已完成第一版     | 完成       | 已实现并实际调用 8 个角色明确的 Agent。                                         |
| LangGraph 编排      | 已完成第一版     | 完成       | 已实现主图、ReAct 检索循环、Reflection 审核循环及循环终止条件。                 |
| 推理/规划机制       | 已完成           | 完成       | 实现条件式 ReAct 与 Red Team 驱动的 Reflection；简化 ToT 尚未实现。             |
| 短期记忆            | 已完成           | 完成       | LangGraph State 与 SQLite checkpointer 均已接入实际运行。                       |
| 长期记忆            | 已完成第一版     | 完成       | 已实现 SQLite + Chroma 案例记忆的跨运行写入、检索和质量分级。                   |
| 工具调用            | 已完成           | 完成       | 已实现并验证 RAG、案例记忆、缓存/联网搜索、可信度、时间线及正文抽取工具。       |
| DeepSeek API 接入   | 已实现；当前版本 smoke 待复采 | 部分完成   | 历史真实运行存在，但发布前需在冻结 commit 记录 provider/model、run ID 与快照 hash。 |
| Streamlit 演示界面  | 已完成基础版     | 完成       | 已实现输入、Demo、证据、红队、报告展示与下载。                                  |
| 自动化测试          | 已完成回归覆盖   | 完成       | 2026-07-12 的 release runner 记录 `pytest -q` 为 **66 passed**，Ruff 与语料校验均通过。 |
| 冻结评测与消融实验  | 已完成（受控协议） | 完成       | 6 条冻结案例 × 4 profile = 24 次 fake/cache 运行；仅用于回归与架构对比，不代表真实世界泛化。 |
| 实验报告 PDF        | 未完成           | 待办       | 需要基于已冻结的运行日志、架构图、评测结果撰写并导出。                                  |
| 最终 ZIP 与邮件提交 | 未完成           | 待办       | 需在报告完成后 clean-room 复现、打包、检查和提交。                                      |

## A.2 已实现的工程结构

当前核心实现位于 `code/`，主要目录和作用如下：

```text
code/
├── app.py                         # Streamlit 演示入口
├── main.py                        # CLI 运行入口
├── environment.yml                # Miniconda 环境定义
├── requirements.txt               # Python 依赖
├── README.md                      # 安装、运行与验证说明
├── config/                        # 模型、Prompt、来源规则和 Demo 配置
├── data/
│   ├── rag_docs/                  # 本地 RAG 资料
│   ├── seed_memory/               # 长期记忆种子案例
│   ├── search_cache/              # 离线可复现搜索缓存
│   └── eval_cases/                # 冻结评测案例
├── truthforge/
│   ├── agents/                    # 8 个 Agent
│   ├── graph/                     # LangGraph 主图与路由
│   ├── memory/                    # 短期、长期记忆与初始化
│   ├── models/                    # Pydantic 领域模型与 State
│   ├── observability/             # JSONL 运行日志
│   ├── services/                  # 配置、模型适配、置信度计算
│   └── tools/                     # RAG、搜索、可信度、时间线等工具
├── scripts/                       # 数据初始化、评测、提交检查脚本
└── tests/                         # unit / integration / e2e 测试
```

运行生成的 SQLite、Chroma、JSONL 日志和报告会落在 `code/data/runtime/`、`code/outputs/logs/` 与 `code/outputs/reports/`。这些运行产物通过 `.gitignore` 排除，不会被误提交。

## A.3 多 Agent 实现情况

项目实际实现下列 8 个 Agent。每个 Agent 都有独立 Prompt、独立 LLM 调用、Pydantic 结构化输出和对后续 State、路由或最终报告的实际影响。

| Agent               | 主要输入                                   | 输出 / 写入 State                        | 对后续流程的实际影响                                           |
| ------------------- | ------------------------------------------ | ---------------------------------------- | -------------------------------------------------------------- |
| Claim Agent         | `user_query`                             | 可核查`claims`、优先级、所需证据与条件 | 决定每个检索任务的对象和方向。                                 |
| Evidence Agent      | claim、当前证据、检索预算、verified memory | `EvidenceAction`、新证据、检索计数     | 以 ReAct 决定调用 RAG、Web Search 或结束检索。                 |
| Credibility Agent   | 可信度工具评分                             | `AgentReview`                          | 审查摘要写入 State，并连同证据评分传给 Verdict 和最终报告。    |
| Timeline Agent      | 事件、日期和时间冲突                       | `AgentReview`、时间线冲突              | 高风险时间冲突会降低 Verdict 置信度，并进入最终报告。          |
| Contradiction Agent | claims、证据                               | `contradictions`、`AgentReview`      | 识别绝对化表达、条件遗漏等问题，供 Verdict 和报告使用。        |
| Verdict Agent       | 证据、可信度、时间线、审查摘要、红队反馈   | `initial_verdict` / `final_verdict`  | 给出每个 claim 的标签、置信度、引用 evidence ID 与未解决问题。 |
| Red Team Agent      | 初步 verdict、claims                       | `red_team_issues`                      | 要求补证据时回到 Evidence；只需收紧措辞时回到 Verdict。        |
| Explanation Agent   | final verdict、已有证据、时间线、审查摘要  | `key_conclusions` / `short_report`     | 仅使用既有 evidence 生成结构化结论；最终 Markdown 由确定性 Formatter 生成。 |

关键约束：纯规则的可信度计算、日期比较、向量检索等模块统一计作 Tool，而不是虚报为 Agent；Agent 的模型输出均以结构化对象进入 State 或报告。

## A.4 LangGraph 工作流与推理机制

当前实际工作流为：

```text
START
  → initialize
  → Claim Agent
  → Case Memory Recall
  → Evidence Agent / ReAct
       ├─ rag_search
       ├─ web_search（仅在证据缺口或时间核验需要时）
       └─ finish
  → Credibility Agent + Credibility Tool
  → Timeline Agent + Timeline Tool
  → Contradiction Agent
  → Verdict Agent（初判）
  → Red Team Agent
       ├─ 无问题 / 到达上限 → Explanation Agent
       ├─ 缺少证据 → Evidence Agent
       └─ 措辞或推理问题 → Verdict Agent
  → Memory Commit
  → END
```

### A.4.1 ReAct

Evidence Agent 根据每个 claim 的现有证据、RAG 充分性、联网搜索次数和长期记忆策略选择下一步：

- 没有本地可追溯证据时，优先 `rag_search`；
- 本地 RAG 证据直接、相关且充分时，选择 `finish`，不调用 Web；
- 本地证据不足，或传闻含“今天 / 刚刚 / 去年 / 日期 / 时间”等时间线指向时，调用 `web_search`；
- 达到 `max_search_steps_per_claim` 或 `max_web_calls_per_claim` 后结束，避免无限循环。

系统日志记录每次 `route_reason`、工具名称、输入摘要、结果引用、耗时和错误码，而不记录或展示模型隐藏思维链。

### A.4.2 Reflection

Verdict Agent 先产生初判，Red Team Agent 随后主动检查：

- 是否遗漏设备状态、环境、配件或其他适用条件；
- 是否过度自信；
- 是否缺少关键可追溯证据；
- 是否存在时间线或证据冲突。

如果问题属于措辞/推理，图会返回 Verdict Agent；如果是缺证据，会重新开放对应 claim 的检索任务。`max_revision_count` 默认值为 2，超过上限后强制生成带未解决问题的报告。

当前主 Demo 已验证一次真实的 Reflection 轨迹：初判之后，Red Team 要求补充“正规设备、劣质配件、电池老化和高温”等条件，系统返回 Verdict 修订，最终置信度从初判值下降并生成修订说明。

### A.4.3 简化 ToT

`HypothesisScore` 数据模型已预留，但“多路径候选假设生成—打分—选择”的简化 ToT 尚未接入主图。因此当前报告与答辩中应诚实表述为：**已实现 ReAct 和 Reflection；ToT 为后续增强项，不应宣称已完成。**

## A.5 记忆机制实现情况

### A.5.1 短期记忆

短期记忆由 `TruthForgeState` 与 LangGraph SQLite checkpointer 共同实现：

- `EvidenceAction` 与 state 会记录每步检索 query、动作、是否应用 verified-memory strategy 及 memory ID；可通过 full/no-memory 对照证明长期记忆改变检索计划而不替代当前证据。
- 使用 `thread_id` 区分单次运行，节点间通过 State 传递而不是重新拼接无状态 Prompt；
- SQLite checkpointer 保存运行检查点，满足中断检查、复现与后续恢复的基础条件。

### A.5.2 长期记忆

长期案例记忆使用双层持久化：

- **SQLite**：保存案例标题、谣言模式、结论、关键证据、核验策略、质量状态与去重 hash；
- **Chroma `case_memory` collection**：保存案例的向量索引，实现语义相似案例检索；
- **质量控制**：种子案例为 `verified`；运行后自动写入案例为 `provisional`；Evidence Agent 只使用 `verified` 案例的策略，避免低质量自生成案例污染未来决策；
- **跨运行验证**：已有 integration test 创建案例、重新实例化 SQLite/Chroma 仓库后检索同一 `memory_id`，证明记忆不是单次内存变量。

知识库 RAG 与案例长期记忆严格分开：RAG 使用 `knowledge_docs` collection，只读资料；历史案例使用 `case_memory` collection，可跨运行写入与召回。

## A.6 工具调用实现情况

| 工具              | 当前实现                                                | 主要输出                            | 当前验证状态                                        |
| ----------------- | ------------------------------------------------------- | ----------------------------------- | --------------------------------------------------- |
| RAG Tool          | Chroma 本地持久化索引 + 确定性中文/多语 token embedding | 相关文档、来源、相关度、片段        | 已验证。                                            |
| Case Memory Tool  | SQLite + Chroma 双存储                                  | `memory_id`、相似度、历史核验策略 | 已验证跨实例持久化。                                |
| Web Search Tool   | `cache` / `live` / `off` 模式；默认 Demo 使用缓存 | title、URL、snippet、来源类型、日期 | 缓存模式已验证；live 模式保留但不作为日常测试依赖。 |
| Text Extract Tool | `requests` + `trafilatura`，带超时与页面大小限制    | 页面正文片段                        | 已实现，未覆盖复杂站点适配。                        |
| Credibility Tool  | 来源类型、原始性、链接、匿名性、日期等可复算规则        | 0–1 分数、等级、因素、理由         | 已有单元测试。                                      |
| Timeline Tool     | 日期提取与跨年跨度检测                                  | events、`old_news_repost` 等冲突  | 已有单元与 E2E 测试。                               |

工具统一返回调用 ID、工具名、输入摘要、状态、错误码、缓存命中和耗时；所有工具结果均写入 JSONL 轨迹。

## A.7 数据、Demo 与真实运行证据

### A.7.1 当前预置数据

- 本地 RAG 文档：锂电池充电安全、来源可信度规则、时间线核验规则；
- verified seed memory：手机整夜充电绝对化谣言、旧事故被包装成今天发生；
- 搜索缓存：手机充电案例与 2023 原始报道 / 2025 转发帖的旧闻新传案例；
- 冻结评测集：6 条离线案例，覆盖绝对化误导、旧闻新传、安全禁忌、正向事实、诈骗条件和证据不足；在 fake/cache 条件下执行 4 profile × 6 案例的受控消融。

### A.7.2 已验证的离线 Demo

1. **手机整夜充电一定会爆炸**

   - 长期记忆命中 `tech_001`；
   - ReAct 先使用 RAG；由于 RAG 证据直接且相关，跳过 Web；
   - Credibility、Timeline、Contradiction、Verdict、Red Team、Explanation 均完成；
   - 识别“存在风险”不等于“必然爆炸”，结果为 `误导性表述`；
   - Red Team 触发一次 Reflection 修订。
2. **旧闻新传**

   - 长期记忆命中 `timeline_001`；
   - RAG 提供时间核验方法，Evidence Agent 因时间指向继续调用缓存 Web Search；
   - 获得 2023 年原始报道与 2025 年转发帖；
   - Timeline Tool 产生 `old_news_repost`、`high` 严重度冲突；
   - Verdict 的理由和置信度实际消费了该冲突；最终结果为 `基本不实`。

### A.7.3 DeepSeek V4 Pro 真实 API 验证

DeepSeek 兼容层已经过三轮真实调试并最终成功完成端到端运行：

- 初始问题 1：DeepSeek 不支持 LangChain 默认 `response_format: json_schema`；
- 初始问题 2：DeepSeek V4 thinking mode 不接受 LangChain 强制 `tool_choice`；
- 最终适配方案：
  - 对 `deepseek-v4-*` 明确传入 `extra_body={"thinking": {"type": "disabled"}}`；
  - 不使用强制 function calling；
  - 使用 DeepSeek 官方支持的 `response_format={"type": "json_object"}`；
  - 在 Prompt 中提供 Pydantic JSON Schema，在本地执行 `model_validate_json`；
  - 默认模型请求超时提高为 120 秒，并缩短 Explanation Agent 的模型输入片段。

已使用项目当前 `.env` 中的真实配置成功运行：

```bash
cd code
conda activate truthforge
python main.py \
  --query "手机整夜充电一定会爆炸吗？" \
  --search-mode cache
```

成功运行返回的真实运行 ID：

```text
d8d54346-0acf-4a1f-b29b-f60b54d91c5a
```

真实模型结论指出“现代智能手机通常配有电池管理和充电保护机制，事故多与缺陷、非认证配件、高温或损坏有关”，对“整夜充电一定爆炸”的绝对化说法给出反驳。该次真实运行证明模型配置、API Key、DeepSeek V4 Pro 请求参数、结构化 JSON 校验和完整图流程能够共同工作。

## A.8 可靠性、安全与可追溯性控制

已实施控制包括：

1. API Key 只从 `.env` 读取，`.env` 在 `.gitignore` 中排除；
2. JSONL 日志对名称含 `api_key`、`authorization`、`token`、`secret` 的字段做脱敏；
3. 网页结果视为外部不可信数据，工具输出与 Prompt 角色隔离；
4. Explanation Agent 接收已有 evidence ID 和片段，禁止以报告生成名义引入证据池外的事实；
5. 每项证据关联 `claim_id`、`evidence_id` 与 `source_id`，报告包含来源定位符或 URL；
6. 来源评分对匿名截图、无日期、营销化表达和不可追溯性降权；
7. 多个转载不能因数量增加而自动被当成独立来源；
8. 搜索、修订、工具错误与图递归均有预算或上限，防止无限循环；
9. 工具超时、空结果和离线模式均通过状态字段保留错误/缺口，而不是伪造成功结果；
10. 运行时 SQLite、Chroma、日志和报告均不提交，避免将临时数据或潜在敏感内容带入最终代码包。

## A.9 测试与质量验证

当前已实现并通过的自动测试覆盖：

| 测试层级      | 已覆盖内容                                                                                                                                                   |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 单元测试      | 来源独立性聚合、引用守卫、语料与 live snapshot 哈希、搜索 provider、DeepSeek JSON mode、关闭 thinking mode、TUI 与提交 ZIP 验证。 |
| 集成测试      | RAG/种子数据初始化重复执行；案例长期记忆跨 SQLite/Chroma 实例持久化、verified-memory 对检索计划的影响以及 profile 隔离。 |
| E2E 测试      | 6 条冻结案例、4 profile × 6 受控消融、RAG 优先/缓存 Web 路由、Citation Guard、离线完整图与报告生成，以及 8 个模型 Agent 节点持续失败时的安全降级。 |
| 代码质量      | `ruff check .`、`pytest -q`、`scripts/verify_corpus.py` 与 `scripts/verify_release.py`。 |
| 真实 API 验证 | DeepSeek V4 Pro 从 CLI 输入到最终文本报告的完整运行。                                                                                                        |

截至本报告时间，执行：

```bash
cd code
conda run -n truthforge python scripts/verify_release.py
```

2026-07-12 的 release runner 结果为：

```text
verified 11 stored source snapshots
66 passed
All checks passed!
离线 battery_overnight Demo completed
```

该验证还覆盖持续模型失败的受限降级：Claim、Evidence、Credibility、Timeline、Contradiction、Verdict、Red Team、Explanation 与单 Agent Baseline 任一结构化调用失败时，图均记录结构化 warning、保持有界路由，并继续通过 Citation Guard 生成报告；裁决失败会收敛为 `缺乏证据`，不会伪造已获模型结论。

离线消融脚本：

```bash
conda run -n truthforge python scripts/run_eval.py
```

固定 `fake-model + cache` 条件下，6 条冻结案例与 4 个 profile 共完成 24 次运行。每个 profile 的完成率、标签正确数、fact coverage、Citation Guard 通过率、调用数、耗时、Reflection 与 memory 指标已写入 `outputs/eval/summary.csv`；`metadata.json` 固定了协议版本、配置/语料哈希、Python 版本和 Git revision。E06 的事实覆盖率为不适用，不作为满分计入平均值。该结果用于确定性回归与架构对比，不能替代真实模型或真实联网搜索的泛化评测。

## A.10 运行、开发与演示方法

### A.10.1 环境

项目统一使用 Miniconda，不使用 Python `venv`：

```bash
cd code
conda env create -f environment.yml
conda activate truthforge
```

### A.10.2 初始化与离线 Demo

```bash
python scripts/init_data.py
python main.py --case battery_overnight --search-mode cache --fake-model
python main.py --case old_news_repost --search-mode cache --fake-model
```

### A.10.3 DeepSeek 真实模型

在 `code/.env` 配置真实密钥（不提交）：

```dotenv
OPENAI_API_KEY=你的_API_KEY
OPENAI_BASE_URL=https://api.deepseek.com
TRUTHFORGE_MODEL_PROVIDER=openai_compatible
TRUTHFORGE_MODEL_NAME=deepseek-v4-pro
TRUTHFORGE_SEARCH_MODE=cache
```

然后运行：

```bash
python main.py --query "手机整夜充电一定会爆炸吗？" --search-mode cache
```

### A.10.4 Streamlit

```bash
streamlit run app.py
```

界面可以选择 Demo、输入传闻、选择搜索模式，并查看主张、证据、红队反馈、报告和下载结果。

## A.11 当前未完成事项与后续计划

下列项目尚未完成，不应在课程报告中虚报：

### P0：提交前必须完成

1. **人工引用核验与结果筛选**：为 6 个冻结案例各抽查至少一个报告引用与其 source snapshot 的支持关系，并保留一条 Reflection、旧闻时间线与证据不足/工具失败轨迹；
2. **真实服务 smoke evidence**：在冻结 commit 上单独记录 live-model、live-search 或组合运行的 provider/model、时间、run ID、snapshot hash 和失败类型；这些记录不混入 fake/cache 消融；
3. **实验报告 PDF**：撰写架构、Prompt、推理、记忆、工具、实验、消融、失败分析、伦理与局限；
4. **clean-room 验收**：在新 Conda 环境安装、初始化、执行 `verify_release.py`、检查 README、确认无 API Key 和绝对路径；
5. **最终打包**：创建仅含 `code/` 与 `实验报告.pdf` 的 `学号_姓名_作业编号.zip`，再运行强化后的 `scripts/verify_submission.py`。

### P1：建议完成

1. 将 `HypothesisScore` 接入可验证的简化 ToT；
2. 增强网页提取的站点适配和日期元数据提取；
3. 将 Streamlit 的 State、工具调用和 Reflection 差异以更清晰的时间线形式可视化；
4. 已实现真实模型失败的图级安全降级：结构化 Agent 调用持续失败时保留确定性工具结果或生成受限 `缺乏证据` 裁决，写入可审计 warning，并继续经过 Citation Guard；该路径已由 E2E 回归验证，不会产生无注册引用或无界循环。
5. 固定依赖锁定版本，减少环境重建时的兼容性风险。

### P2：明确不纳入本次作业范围

- 多用户、账户体系、权限管理；
- 通用网页爬虫、反爬处理和大规模实时搜索；
- 分布式 Agent 执行；
- 自动向社交媒体发布内容；
- 复杂数据库后台、登录注册和与作业目标无关的可视化；
- 声称已经实现但实际上未验证的 ToT、复杂图表或多模型对比。

## A.12 最终交付前检查清单

- [X] 多 Agent 角色、Prompt、独立 LLM 调用与状态影响已实现；
- [X] ReAct 与 Reflection 已实现并有实际轨迹；
- [X] 短期和长期记忆已参与系统运行；
- [X] 至少两种工具已实际调用；
- [X] DeepSeek V4 Pro 真实 API 已端到端验证；
- [X] 离线 Demo、基本 UI、日志、报告产物和测试已建立；
- [X] 当前静态检查和自动测试通过；
- [X] 6 条冻结案例与 full / 单 Agent / 去反思 / 去长期记忆的 24 次受控消融完成；
- [ ] 人工引用抽查、失败案例分析和课堂展示截图完成；
- [ ] `实验报告.pdf` 完成；
- [ ] 全新 Conda 环境 clean-room 复现完成；
- [ ] 最终 ZIP 命名、结构验证与邮件提交完成。

## A.13 当前结论

当前系统已完成核心多智能体工作流、证据/引用完整性边界、6-case × 4-profile 的可复现离线消融、来源独立性聚合、memory 检索计划轨迹与强化的 release/submission 验证。剩余交付风险集中在人工引用核验、真实服务 smoke evidence、PDF、clean-room 复现和最终 ZIP，而不是主图或基础测试覆盖。

## A.14 后续实现与真实验证更新（2026 年 7 月 11 日）

本报告初版后，系统完成了以下增量实现与验证：

1. 本地 RAG 从简短证据卡升级为 11 份带 SHA-256 的来源快照，其中包括用户提供的 Apple、Samsung、Google、USFA、CPSC 与 FTC 原始 Markdown 转录；当前索引生成 44 个正文 chunk。
2. 接入 Tavily 主搜索 provider，支持 `off`、`cache`、`live` 与 `auto` 模式。Tavily 返回的 Markdown 正文优先写入运行时快照并记录 hash；缺少正文时才使用 HTTP 正文抽取。相同 query 的 `auto` 第二次运行已实测命中 hash-verified cache，不发起第二次 Tavily 搜索或 HTTP 抽取。
3. 当前代码已完成三条真实模型、缓存模式的有限验证：手机整夜充电（多来源与 Reflection）、旧闻新传（时间线冲突）和匿名校园事故（证据不足降级）。三条运行均完成，日志显示 8 个 Agent 都进行了真实模型调用；手机案例的联网检索被硬性限制为每个 claim 最多一次。
4. Contradiction 和 Red Team 已由真实模型的结构化输出驱动 state 与修订路由；Citation Guard 继续拒绝 snippet-only、丢失快照和不存在的 Evidence ID。真实运行中发现的 schema 回显、超出 Web 预算和降级报告残留未引用文本问题均已修复，并通过回归测试。

截至该更新，release runner 记录 **66 passed**、Ruff 通过、语料校验确认 **11** 份存储快照。6×4 评测固定使用 fake-model/cache，并在 `outputs/eval/metadata.json` 中记录版本、哈希与运行环境；它不构成真实模型 6×4 消融实验，也不构成真实模型与 Tavily 联合端到端评测的结论。
