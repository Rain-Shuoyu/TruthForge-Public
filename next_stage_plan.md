
可以。下面按你现在的工程状态，给出一套**可以直接交给开发者实施的落地方案**。

整体建议是：

> 固定“手机整夜充电一定会爆炸”为主 Demo；完成 6 条案例、4 个配置的简单消融；给现有 Web Search Tool 接入 Tavily；最后增加一个纯规则的 Citation Guard 节点。

你的进度报告已经具备 `cache / live / off` 搜索模式，因此联网搜索不需要重做架构，只需要补充一个稳定的 live provider。

---

# 一、主 Demo 谣言与 RAG 资料包

## 1. 选择的谣言

> **“手机整夜充电一定会爆炸。”**

推荐原因：

* 足够常见，普通用户容易理解；
* 谣言中包含“一定”这种明显的绝对化表达；
* 有权威厂商资料明确说明正常充电保护机制；
* 也有政府安全资料说明损坏电池、高温、劣质充电器等真实风险；
* 最终结论不是简单的“真”或“假”，而是更适合多 Agent 分析的“误导性表述”。

建议拆成四个 Claim：

| Claim ID | 可核查命题                                             |
| -------- | ------------------------------------------------------ |
| C1       | 手机整夜连接充电器是否会持续过充                       |
| C2       | 正常手机是否存在充满后停止或限制充电的机制             |
| C3       | 手机充电过程中是否存在起火、过热或爆炸风险             |
| C4       | 风险是否主要与电池损坏、高温、非合规配件或制造缺陷有关 |

预期最终结论：

```text
标签：误导性表述

正常、未损坏的现代智能手机使用合规充电器时，
通常具备充电管理和温度保护机制，因此“整夜充电一定爆炸”
属于绝对化夸大。

但电池损坏、异常高温、劣质或不兼容充电器、制造缺陷等因素
确实可能增加过热、起火或人身伤害风险。
```

Apple 明确说明 iPhone 充满后会自动停止充电，并称可以整夜连接充电器；同时也指出充电产生的热量、高环境温度会影响电池。Samsung 的官方支持页面也表示 Galaxy 手机达到 100% 后不会继续传输能量，但要求避免在枕头、沙发等散热不良位置充电，并使用原装或认可的充电器。([Apple Support][1])

---

## 2. 建议下载的 RAG 资料

### A. 必须下载：6 份

| 本地文件名                        | 下载或访问链接                                                                                                                                               | 主要用途                                                             |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------- |
| `apple_iphone_charging.md`      | [Apple：Charge and maintain your iPhone battery](https://support.apple.com/en-us/105105)                                                                      | 证明 iPhone 充满后停止充电、可以夜间连接，以及温度和充电优化机制     |
| `apple_iphone_safety.md`        | [Apple：Important safety information for iPhone](https://support.apple.com/guide/iphone/important-safety-information-iph301fc905/ios)                         | 证明损坏电池、非合规适配器、非正规维修可能造成过热、火灾或伤害       |
| `apple_power_adapter_safety.md` | [Apple：About Apple USB power adapters](https://support.apple.com/en-us/120548)                                                                               | 说明适配器安全标准以及不合规适配器的风险                             |
| `samsung_overnight_charging.md` | [Samsung：Curiosities about the battery of your Galaxy phone](https://www.samsung.com/latin_en/support/mobile-devices/battery-curiosities-about-the-battery/) | 证明正常 Galaxy 手机达到 100% 后不会继续传输能量，并提供过夜充电条件 |
| `usfa_battery_safety.pdf`       | [USFA：Lithium-Ion Battery Safety for Electronic Devices PDF](https://www.usfa.fema.gov/downloads/pdf/publications/lithium-ion-battery-safety-handout.pdf)    | 说明使用厂商充电器、避免插座过载和正规维修等安全条件                 |
| `cpsc_battery_hazards.md`       | [CPSC：Batteries](https://www.cpsc.gov/Regulations-Laws--Standards/Voluntary-Standards/Topics/Batteries)                                                      | 说明电池和充电器确实存在过热、火灾、触电和召回风险                   |

Apple 的安全文档指出，损坏的电池可能造成过热、火灾或伤害，未达到安全标准的适配器也可能带来严重风险。美国消防管理局建议使用制造商提供的充电器；CPSC 则记录了电池和充电器在使用、储存和充电期间可能出现的过热和火灾危害。([Apple Support][2])

### B. 建议下载：3 份增强资料

| 本地文件名                              | 下载或访问链接                                                                                                                                   | 主要用途                                                     |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------ |
| `google_pixel_charging.md`            | [Google：Charge your Pixel phone](https://support.google.com/pixelphone/answer/7106961?hl=en)                                                     | 提供另一个厂商的充电优化、80% 限制、温控暂停充电资料         |
| `samsung_battery_care.md`             | [Samsung：Galaxy Battery Care and Maintenance](https://www.samsung.com/us/support/galaxy-battery/care-and-maintenance/)                           | 说明原装充电线、兼容充电器和长期连接对电池寿命的影响         |
| `cpsc_high_energy_battery_report.pdf` | [CPSC：High Energy Density Batteries Status Report PDF](https://www.cpsc.gov/s3fs-public/High_Energy_Density_Batteries_Status_Report_2_12_18.pdf) | 提供 BMS、制造缺陷、充电电流、电压、温度和系统安全的技术依据 |

Google 的官方支持资料说明 Pixel 会根据温度调整或暂停充电，并提供自适应充电和 80% 充电限制。CPSC 的技术报告则把电池管理系统、制造质量和电池—充电器—终端产品的整体安全列为关键因素。([Google Hilfe][3])

---

## 3. 不要直接把完整网页全部塞进向量库

推荐为每个来源制作一个标准化 Markdown 文档：

```text
---
source_id: SRC_APPLE_001
title: Charge and maintain your iPhone battery
organization: Apple
source_type: manufacturer_official
url: https://...
retrieved_at: 2026-07-11
language: en
applicable_scope: iPhone
---

# 原始结论摘要

# 支持的 Claim
- C1
- C2

# 关键事实
- iPhone 充满后会停止充电。
- 电量下降后可能恢复充电。
- 高温可能影响电池寿命，系统可能限制充电。

# 限制条件
- 只适用于 iPhone，不能直接推广至所有手机。
- 前提是设备、电池和充电配件处于正常状态。

# 原文片段
保留少量最关键的原始内容。

# 中文规范化摘要
忠实翻译和整理，不新增原文没有的结论。

# 检索关键词
手机 过夜充电 整夜充电 过充 充满 停止充电
电池管理 高温 充电保护
```

这比保存整页 HTML 更适合 RAG，也能减少导航栏、Cookie 提示和广告文字对检索的干扰。

---

## 4. 切分与索引建议

建议参数：

```text
Chunk 大小：400～700 tokens
Chunk overlap：80～120 tokens
Top-K：4
按标题和小节切分：开启
一个 Chunk 混合多个来源：禁止
```

每个 Chunk 必须保留：

```text
source_id
document_id
title
organization
source_type
url
retrieved_at
applicable_scope
chunk_index
content_hash
```

由于当前资料大部分是英文，而用户查询是中文，建议每份资料都保存：

```text
原文关键片段
+ 中文忠实摘要
+ 中文检索关键词
```

如果当前使用的是基于 token 的确定性 embedding，这一步尤其重要，否则中文查询和英文资料之间的召回可能较弱。

---

## 5. CPSC 大报告的处理方式

`High Energy Density Batteries Status Report` 有 222 页，不要完整切分。

只提取：

* PDF 第 2 页：BMS、制造质量和系统安全；
* PDF 第 3 页：事故、冲击、热、冷、质量缺陷等风险；
* 涉及手机或充电器的相关段落。

输出一个精简文档：

```text
cpsc_battery_report_selected.md
```

这样既能保留技术权威性，也不会让大量不相关内容污染检索。

---

# 二、简单消融实验设计

这不是论文，不需要做复杂统计。建议采用：

> **6 条案例 × 4 个系统配置 = 24 次运行。**

每个配置、每个案例只运行一次，统一使用低 temperature 和缓存搜索。

---

## 1. 测试案例

建议选 6 条：

| Case | 传闻类型                                             | 预期标签   |
| ---- | ---------------------------------------------------- | ---------- |
| E01  | 手机整夜充电一定会爆炸                               | 误导性表述 |
| E02  | 一条 2023 年事故新闻被说成今天刚发生                 | 基本不实   |
| E03  | 损坏、鼓包的锂电池继续使用没有问题                   | 虚假信息   |
| E04  | 正规手机达到 100% 后通常会停止或管理充电             | 基本真实   |
| E05  | 只要扫描二维码，银行卡里的钱就会被自动转走           | 误导性表述 |
| E06  | 某校园匿名群称某设备发生事故，但没有时间、地点和来源 | 缺乏证据   |

E06 可以是你自己构造的证据不足案例，用来验证系统不会强行得出真假结论。

---

## 2. 四个实验配置

### 配置 A：完整系统

```text
8 Agent
RAG 开启
缓存搜索开启
长期记忆开启
Red Team / Reflection 开启
可信度和时间线工具开启
```

这是主系统。

### 配置 B：移除 Reflection

其他部分不变：

```text
Verdict Agent 初判
→ 直接进入 Explanation Agent
```

关闭：

```text
Red Team Agent
重新检索
重新判定
```

目的：

> 验证 Reflection 是否能发现条件遗漏、绝对化措辞或过度自信。

### 配置 C：移除长期记忆

关闭：

```text
Case Memory Recall
Case Memory Commit
```

保留：

```text
RAG 知识库
搜索工具
其他 Agent
```

目的：

> 验证长期记忆是否减少搜索步骤、改善核验策略或提高关键事实覆盖率。

注意：

> 移除长期记忆不等于移除 RAG。

### 配置 D：单次单 Agent 基线

新增一个简单的 `Baseline Agent`：

输入：

```text
用户问题
RAG Top-4 结果
缓存搜索 Top-4 结果
```

一次性输出：

```text
主张
结论
理由
证据 ID
短报告
```

它不包含：

```text
多 Agent 分工
Red Team
Reflection
长期记忆
动态工具选择
```

为了简单，Baseline Agent 不必自主调用工具，可以由固定的预检索函数先提供相同数量的 RAG 和 Web 结果。

---

## 3. 统一实验条件

所有配置必须保持一致：

```text
相同 LLM
相同 temperature
相同 max_tokens
相同 6 条案例
相同 RAG 数据
相同缓存搜索结果
相同最大证据数量
相同输出标签体系
```

推荐：

```text
temperature = 0 或模型支持的最低值
search_mode = cache
max_revision_count = 2
```

---

## 4. 只统计五个简单指标

### 指标 1：标签是否正确

```text
正确 = 1
错误 = 0
```

### 指标 2：关键事实覆盖

每个案例提前列出 2～4 个必须出现的事实。

例如 E01：

```text
正常手机存在充电管理机制
高温会增加风险
损坏电池或非合规配件会增加风险
“一定爆炸”属于绝对化
```

评分：

```text
覆盖率 = 命中的 required facts / 全部 required facts
```

### 指标 3：引用完整性

```text
所有关键结论均有有效 evidence ID = 1
否则 = 0
```

### 指标 4：运行开销

记录：

```text
总耗时
LLM 调用次数
工具调用次数
```

### 指标 5：修订效果

只对完整系统记录：

```text
Red Team 是否触发
初判和终判是否不同
修订是否补充了必要条件
```

---

## 5. 最终结果表

报告中只需一张主表：

| 配置          | 标签正确数 / 6 | 平均关键事实覆盖率 | 引用完整率 | 平均工具调用 | 平均耗时 |
| ------------- | -------------: | -----------------: | ---------: | -----------: | -------: |
| 完整系统      |                |                    |            |              |          |
| 无 Reflection |                |                    |            |              |          |
| 无长期记忆    |                |                    |            |              |          |
| 单 Agent      |                |                    |            |              |          |

再加一张 Reflection 案例表：

| 案例         | 初判 | Red Team 问题 | 最终判定 |
| ------------ | ---- | ------------- | -------- |
| 手机整夜充电 |      |               |          |

不需要做显著性检验、置信区间或复杂图表。

---

## 6. 工程实现方式

通过配置开关完成，不要复制四套代码：

```text
ENABLE_REFLECTION=true/false
ENABLE_CASE_MEMORY=true/false
RUN_MODE=multi_agent/single_agent
SEARCH_MODE=cache
```

评测脚本输出：

```text
outputs/eval/
├── full_results.json
├── no_reflection_results.json
├── no_memory_results.json
├── single_agent_results.json
└── summary.csv
```

---

# 三、联网搜索工具支持方案

## 1. 推荐方案：Tavily

对于你的 LangGraph 项目，优先推荐 Tavily。

官方当前提供 `langchain-tavily` 包，旧的 `langchain_community` Tavily 工具已经被官方标记为弃用；新包可直接用于搜索和内容提取。([Tavily Docs][4])

安装：

```text
pip install -U langchain-tavily
```

环境变量：

```text
TAVILY_API_KEY=...
```

建议在现有 Web Search Tool 内实现：

```text
provider = tavily
```

而不是让 Evidence Agent 直接依赖 Tavily 类。

---

## 2. Provider 抽象

建议定义统一接口：

```text
SearchProvider.search(
    query,
    max_results,
    include_domains,
    exclude_domains,
    time_range
) -> SearchResult[]
```

统一返回：

```json
{
  "search_result_id": "SR001",
  "title": "页面标题",
  "url": "https://...",
  "snippet": "摘要",
  "published_at": "2025-01-01",
  "retrieved_at": "2026-07-11T10:00:00",
  "provider": "tavily",
  "domain": "support.apple.com",
  "raw_content": null,
  "status": "success"
}
```

这样以后可以替换搜索服务而不修改 Agent。

---

## 3. 推荐搜索模式

把现有三种模式扩展为四种：

| 模式      | 行为                                 |
| --------- | ------------------------------------ |
| `off`   | 完全不搜索                           |
| `cache` | 只读取本地缓存                       |
| `live`  | 强制联网搜索                         |
| `auto`  | 优先缓存，缓存不足时联网，并写回缓存 |

正式评测：

```text
cache
```

课堂演示：

```text
cache
```

开发验证：

```text
live
```

普通用户运行：

```text
auto
```

---

## 4. Evidence Agent 调用搜索的条件

仅在以下情况调用：

```text
RAG 没有直接证据
用户包含“今天、刚刚、目前、最新”等时效词
需要核查具体日期
需要查找原始公告
已有证据全部来自低可信来源
Red Team 明确要求补充外部证据
```

不应每个 Claim 都自动联网，否则：

* 延迟增加；
* 成本增加；
* 结果难以复现；
* 搜索结果噪声变大。

---

## 5. 搜索 Query 生成

不要直接把整个用户问题送进搜索引擎。

例如：

```text
用户输入：
手机整夜充电一定会爆炸吗？
```

生成多条 Query：

```text
smartphone overnight charging official battery protection
site:support.apple.com overnight charging iPhone battery
site:samsung.com overnight charging Galaxy official
lithium ion phone battery charging fire official safety
```

建议 Evidence Agent 输出：

```json
{
  "query": "...",
  "intent": "find_primary_source",
  "preferred_domains": [
    "support.apple.com",
    "support.google.com",
    "samsung.com",
    "cpsc.gov",
    "usfa.fema.gov"
  ]
}
```

---

## 6. 搜索之后必须做正文提取

搜索摘要不能直接作为强证据。

流程应为：

```text
Tavily 返回 URL 和 snippet
→ Text Extract Tool 下载正文
→ 判断正文是否非空
→ 保存正文快照和 hash
→ 生成 Evidence
```

只有当正文提取成功，或者搜索 API 返回了足够可靠的原始正文时，才能标为：

```text
evidence_status = valid
```

只拿到搜索摘要时：

```text
evidence_status = snippet_only
```

并降低可信度。

---

## 7. 备用方案

### Brave Search API

Brave 提供正式 Web Search API，通过 `X-Subscription-Token` 认证，也支持日期新鲜度筛选；其官方还提供面向 LLM 的 Context 接口。([Brave][5])

适合作为：

```text
provider = brave
```

### DDGS

`ddgs` 可以聚合 DuckDuckGo、Bing、Brave 等来源，不一定需要单独申请搜索 API Key，但项目自身将其定位为教育用途。它适合作为本地开发备用，不建议作为课堂 Demo 唯一搜索来源。([GitHub][6])

推荐优先级：

```text
Tavily
→ Brave
→ DDGS 开发备用
→ 本地 cache
```

---

## 8. 联网搜索验收清单

* [ ] Tavily API Key 从 `.env` 加载；
* [ ] API Key 不写入日志；
* [ ] `live` 模式成功返回至少 3 条结果；
* [ ] 搜索结果统一转换为 `SearchResult`；
* [ ] 搜索结果经过 Text Extract Tool；
* [ ] 正文提取结果保存 content hash；
* [ ] live 结果写入本地缓存；
* [ ] API 超时后返回结构化错误；
* [ ] 联网失败时可降级到 cache；
* [ ] 评测脚本不依赖 live 模式；
* [ ] 至少保存一次真实 live 搜索日志；
* [ ] 至少测试一次超时或空结果。

---

# 四、增加 Evidence 与引用完整性约束

这部分建议新增一个纯规则节点：

> **Citation Guard / Evidence Integrity Validator**

它不是 Agent，不调用 LLM，也不增加 Agent 数量。

---

## 1. 核心原则

### 原则一：LLM 不负责生成来源编号

LLM 只能选择已有：

```text
E001
E002
E003
```

不能自行生成：

```text
来源 1
来源 2
某某机构报告
```

### 原则二：报告中的 `[1] [2]` 由程序生成

例如 LLM 输出：

```json
{
  "text": "正常 iPhone 充满后会停止充电。",
  "evidence_ids": ["E003"]
}
```

Formatter 自动解析：

```text
E003 → S002 → Apple 官方页面
```

最终渲染为：

```text
正常 iPhone 充满后会停止充电。[1]
```

来源列表：

```text
[1] Apple, Charge and maintain your iPhone battery, URL...
```

这样可以从结构上杜绝模型编造不存在的“来源 7”。

---

# 五、数据模型调整

## 1. Source Registry

新增或完善：

```json
{
  "source_id": "S001",
  "title": "Charge and maintain your iPhone battery",
  "organization": "Apple",
  "url": "https://...",
  "local_path": null,
  "source_type": "manufacturer_official",
  "retrieved_at": "2026-07-11T10:00:00",
  "content_hash": "sha256:...",
  "access_status": "available",
  "snapshot_status": "stored"
}
```

`access_status`：

```text
available
temporarily_unavailable
invalid
not_checked
```

`snapshot_status`：

```text
stored
missing
corrupted
```

---

## 2. Evidence Registry

```json
{
  "evidence_id": "E001",
  "source_id": "S001",
  "claim_ids": ["C1", "C2"],
  "content": "证据正文片段",
  "stance": "against",
  "credibility_score": 0.92,
  "status": "valid",
  "tool_call_id": "TC012",
  "chunk_id": "DOC001_CHUNK03",
  "content_hash": "sha256:..."
}
```

`status`：

```text
valid
snippet_only
invalid
withdrawn
```

---

## 3. Verdict 输出结构

每个 Claim 必须单独引用证据：

```json
{
  "claim_id": "C1",
  "label": "误导性表述",
  "confidence": 0.86,
  "supporting_evidence_ids": ["E001", "E004"],
  "opposing_evidence_ids": ["E006"],
  "unresolved_questions": []
}
```

---

## 4. Explanation 输出结构

不要让 Explanation Agent 只输出一整段 Markdown。

改为：

```json
{
  "key_conclusions": [
    {
      "conclusion_id": "K001",
      "claim_id": "C1",
      "text": "正常手机通常不会因为整夜连接充电器而持续过充。",
      "evidence_ids": ["E001", "E004"],
      "support_status": "supported"
    }
  ],
  "limitations": [],
  "short_report": "..."
}
```

`support_status`：

```text
supported
partially_supported
insufficient_evidence
```

---

# 六、Citation Guard 验证规则

## 规则 1：Evidence ID 必须存在

```text
报告中出现 E999
但 evidence_pool 中没有 E999
→ 验证失败
```

## 规则 2：Evidence 的 Source ID 必须存在

```text
E003.source_id = S005
但 source_registry 中没有 S005
→ E003 无效
```

## 规则 3：Evidence 必须对应当前 Claim

```text
E003.claim_ids = ["C1"]
却被 C4 使用
→ 拒绝
```

除非明确将 C4 加入该 Evidence 的适用范围。

## 规则 4：每个关键结论至少一个有效 Evidence ID

合法：

```json
{
  "text": "iPhone 充满后会停止充电",
  "evidence_ids": ["E001"]
}
```

非法：

```json
{
  "text": "iPhone 充满后会停止充电",
  "evidence_ids": []
}
```

## 规则 5：“证据不足”可以没有支持证据

合法：

```json
{
  "text": "目前无法确认该校园传闻是否真实",
  "evidence_ids": [],
  "support_status": "insufficient_evidence"
}
```

但它必须说明：

```text
缺少什么证据
搜索过什么
为什么不能判定
```

## 规则 6：无正文、无快照的引用无效

若 URL 当前无法访问：

### 有本地快照和 hash

可以保留：

```text
access_status = temporarily_unavailable
snapshot_status = stored
```

报告注明：

```text
该来源当前无法在线访问，系统使用检索时保存的正文快照。
```

### 没有快照

必须标记：

```text
status = invalid
```

不能继续支撑关键结论。

## 规则 7：Snippet-only 不能独立支持高置信度结论

若某个结论只有搜索摘要：

```text
不得输出高置信度“真实”或“虚假”
```

建议转为：

```text
部分支持
或
缺乏证据
```

---

# 七、工作流修改

当前：

```text
Explanation Agent
→ Memory Commit
→ END
```

改成：

```text
Explanation Agent
→ Citation Guard
   ├─ 全部通过
   │    → Report Formatter
   │    → Memory Commit
   │    → END
   │
   ├─ 引用 ID 错误或格式问题
   │    → Explanation Agent 修复一次
   │
   └─ 关键结论没有有效证据
        → Verdict Agent 降级为“缺乏证据”
        → Explanation Agent
        → Citation Guard
```

增加：

```text
citation_repair_count
```

上限：

```text
1
```

避免循环。

---

# 八、引用失效时的降级策略

## 情况 A：只是模型写错 ID

例如：

```text
模型输出 E009
实际应该是 E006
```

Citation Guard 不自行猜测替换。

处理：

```text
返回 Explanation Agent
并提供允许使用的 evidence ID 列表
```

## 情况 B：Evidence 存在，但来源记录丢失

```text
将 Evidence 标为 invalid
从结论中移除
```

## 情况 C：移除无效证据后，仍有其他有效证据

保留结论，但重新计算：

```text
引用
置信度
来源数量
```

## 情况 D：移除后没有任何有效证据

强制：

```text
label = 缺乏证据
confidence 不得高于 0.45
```

并输出：

```text
当前没有足够、可追溯的有效证据支持确定性判断。
```

## 情况 E：只有一个低可信来源

允许报告：

```text
目前仅找到单一低可信来源，无法完成独立交叉验证。
```

不能输出：

```text
该传闻已被证实
```

---

# 九、Report Formatter 实现要求

来源表必须完全由程序生成。

输入：

```text
key_conclusions
evidence_registry
source_registry
```

输出：

```text
正文
+ 自动编号的引用
+ 来源列表
```

编号规则：

```text
按照来源第一次在正文中出现的顺序编号
同一 source_id 只生成一个编号
多个 Evidence 来自同一来源时复用编号
```

例如：

```text
E001 → S001 → [1]
E002 → S001 → [1]
E003 → S002 → [2]
```

LLM 完全不知道 `[1]`、`[2]`，因此无法伪造编号。

---

# 十、需要新增的模块

建议新增：

```text
truthforge/
├── services/
│   ├── evidence_registry.py
│   └── citation_validator.py
│
├── models/
│   ├── source.py
│   ├── evidence.py
│   └── report.py
│
├── graph/
│   └── citation_routes.py
│
└── utils/
    └── report_formatter.py
```

根据当前项目结构，也可以合并到已有的 models 和 services 文件中，不必为了目录美观过度拆分。

---

# 十一、必须新增的测试

## 单元测试

* [ ] 报告引用不存在的 `E999` 时失败；
* [ ] Evidence 指向不存在的 `S999` 时失败；
* [ ] 关键结论没有 Evidence 时失败；
* [ ] `insufficient_evidence` 结论可以没有 Evidence；
* [ ] Evidence 与 Claim 不匹配时失败；
* [ ] withdrawn Evidence 不得使用；
* [ ] snippet-only Evidence 不得单独支撑高置信度结论；
* [ ] 同一 Source 的多个 Evidence 只生成一个编号；
* [ ] Formatter 不会产生不存在的来源编号。

## 集成测试

* [ ] Explanation 编造 ID 后，系统返回修复；
* [ ] 修复一次后报告通过；
* [ ] 来源失效但有快照时，报告注明使用缓存；
* [ ] 来源失效且无快照时，结论降级；
* [ ] 所有证据失效时输出“缺乏证据”；
* [ ] Citation Guard 达到次数上限后正常终止。

## E2E 测试

* [ ] 手机充电案例所有关键结论均有 Evidence；
* [ ] 最终来源列表中的每个编号均可反查到 Source；
* [ ] 旧闻案例的时间线结论引用了对应时间证据；
* [ ] 证据不足案例不会生成虚假来源；
* [ ] 下载的 Markdown 报告与界面显示使用相同来源表。

---

# 十二、最终开发顺序

按这个顺序做最稳：

## P0：先完成

1. 下载并整理手机充电 RAG 资料；
2. 为每份资料建立 source metadata；
3. 建立 6 条冻结测试案例；
4. 实现 Citation Guard 数据模型；
5. 修改 Explanation Agent 为结构化结论；
6. 实现自动 Report Formatter；
7. 加入引用完整性测试；
8. 跑完整系统回归测试。

## P1：然后完成

9. 接入 Tavily live provider；
10. 实现 live 结果写回缓存；
11. 测试搜索超时与空结果；
12. 增加 `auto` 搜索模式；
13. 完成 24 次简单消融运行；
14. 输出 `summary.csv` 和报告表格。

## P2：提交前完成

15. 保存一条 live 搜索成功日志；
16. 保存一条 Reflection 修订日志；
17. 保存一条证据失效后降级日志；
18. Streamlit 展示 Evidence ID 和来源表；
19. 报告中加入消融结果；
20. clean-room 复现并打包。

这四项完成后，你的项目会从“功能完整”明显提升到“**证据链完整、实验可解释、联网可运行、报告不会伪造引用**”的状态。

[1]: https://support.apple.com/en-us/105105
[2]: https://support.apple.com/guide/iphone/important-safety-information-iph301fc905/ios
[3]: https://support.google.com/pixelphone/answer/7106961?hl=en
[4]: https://docs.tavily.com/documentation/integrations/langchain?utm_source=chatgpt.com
[5]: https://api-dashboard.search.brave.com/app/documentation/web-search/get-started?utm_source=chatgpt.com
[6]: https://github.com/deedy5/ddgs?utm_source=chatgpt.com
