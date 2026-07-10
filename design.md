
下面这份可以直接当作你的**开发落地清单 + 报告设计蓝图**。

# TruthForge 落地清单

## 0. 项目定位

项目名：

**TruthForge：多智能体互联网事件考证与谣言粉碎系统**

一句话：

> 面向互联网传闻，系统通过多 Agent 协作完成主张拆解、证据检索、来源评分、时间线核验、矛盾检测、红队质疑、反思修正和最终辟谣报告生成。

课程要求对应关系：

| 要求          | 落地方式                                  |
| ------------- | ----------------------------------------- |
| ≥4 Agent     | 8 个 Agent                                |
| 推理/规划     | ReAct + Reflection + 简化 ToT             |
| 短期记忆      | LangGraph State                           |
| 长期记忆      | Chroma / FAISS + SQLite                   |
| ≥2 工具      | RAG、联网搜索、可信度评分、时间线检查     |
| 多 Agent 协作 | 图结构工作流 + 审核循环                   |
| 展示效果      | 最终报告 + 证据表 + 可信度评分 + 辟谣文案 |

PPT 的任务要求本身也强调了多 Agent、推理/规划、记忆机制和两类以上工具调用。

---

# 1. 推荐整体技术框架

## 1.1 后端主框架

建议使用：

```text
Python
+ LangGraph
+ LangChain
+ Chroma / FAISS
+ SQLite
+ Streamlit
```

推荐理由：

```text
LangGraph：负责多 Agent 流程编排、循环、条件跳转
LangChain：负责 LLM 调用、工具封装、RAG 管线
Chroma / FAISS：负责长期记忆和本地资料检索
SQLite：负责结构化长期案例存储
Streamlit：负责快速搭建演示界面
```

---

# 2. 文件目录结构

建议项目结构如下：

```text
TruthForge/
│
├── app.py                         # Streamlit 前端入口
├── main.py                        # 命令行测试入口
├── requirements.txt
├── README.md
│
├── config/
│   ├── model_config.yaml          # 模型 API 配置
│   ├── agent_prompts.yaml         # 各 Agent Prompt
│   └── demo_cases.yaml            # 预置 Demo 案例
│
├── data/
│   ├── rag_docs/                  # RAG 原始资料
│   │   ├── food_safety.md
│   │   ├── battery_safety.md
│   │   ├── health_rumor_cases.md
│   │   ├── source_credibility.md
│   │   └── rumor_patterns.md
│   │
│   ├── seed_memory/               # 预置长期记忆
│   │   ├── verified_cases.json
│   │   ├── rumor_templates.json
│   │   └── source_rules.json
│   │
│   └── vector_db/                 # Chroma / FAISS 数据库
│
├── agents/
│   ├── claim_agent.py
│   ├── evidence_agent.py
│   ├── credibility_agent.py
│   ├── timeline_agent.py
│   ├── contradiction_agent.py
│   ├── red_team_agent.py
│   ├── verdict_agent.py
│   └── explanation_agent.py
│
├── tools/
│   ├── rag_tool.py
│   ├── web_search_tool.py
│   ├── credibility_tool.py
│   ├── timeline_tool.py
│   └── text_extract_tool.py
│
├── memory/
│   ├── short_term_state.py
│   ├── long_term_memory.py
│   └── memory_initializer.py
│
├── graph/
│   ├── truthforge_graph.py
│   └── routing.py
│
├── utils/
│   ├── schemas.py
│   ├── json_parser.py
│   ├── logger.py
│   └── report_formatter.py
│
└── outputs/
    ├── reports/
    └── logs/
```

---

# 3. Agent 落地清单

## 3.1 Claim 拆解 Agent

输入：

```text
用户原始传闻
```

输出：

```json
{
  "claims": [
    {
      "id": "C1",
      "claim": "手机整夜充电一定会爆炸",
      "claim_type": "因果判断",
      "check_priority": "high",
      "required_evidence": ["电池安全资料", "事故案例", "厂家说明"]
    }
  ]
}
```

实现重点：

```text
1. 将复杂传闻拆成多个可验证 claim
2. 区分事实性主张、因果性主张、价值判断、预测性主张
3. 给每个 claim 分配检索方向
```

Prompt 要点：

```text
你是互联网传闻拆解专家。
你的任务不是直接判断真假，而是把用户输入拆解成可以被验证的具体命题。
每个命题必须具体、可查证、可被证据支持或反驳。
```

---

## 3.2 Evidence Search Agent

输入：

```text
claims
```

调用工具：

```text
RAG Tool
Web Search Tool
```

输出：

```json
{
  "evidence_pool": [
    {
      "claim_id": "C1",
      "evidence": "正规手机通常具有过充保护机制",
      "source": "battery_safety.md",
      "source_type": "local_rag",
      "stance": "against",
      "date": "unknown"
    }
  ]
}
```

实现重点：

```text
1. 对每个 claim 生成检索 query
2. 先查本地 RAG，再查联网搜索
3. 每个 claim 至少返回支持、反驳、中立三类证据
4. 如果证据不足，标记 missing_evidence
```

推理机制：

```text
ReAct
```

流程：

```text
Thought：当前 claim 缺少什么信息
Action：调用 RAG
Observation：得到本地资料
Thought：本地资料不够，需要联网搜索
Action：调用搜索
Observation：得到网页证据
Final：整理证据池
```

---

## 3.3 Source Credibility Agent

输入：

```text
evidence_pool
```

调用工具：

```text
Credibility Score Tool
```

输出：

```json
{
  "scored_evidence": [
    {
      "evidence_id": "E1",
      "credibility_score": 0.86,
      "score_reason": "来源为权威技术资料，内容可追溯，非匿名截图"
    }
  ]
}
```

评分维度：

```text
来源类型
是否原始来源
发布时间
是否有引用链
是否为匿名截图
是否有明显营销/情绪化表达
是否被多个独立来源支持
```

---

## 3.4 Timeline Check Agent

输入：

```text
claims + evidence_pool
```

调用工具：

```text
Timeline Check Tool
```

输出：

```json
{
  "timeline_events": [
    {
      "event": "网传说法出现",
      "date": "2024-05-01"
    },
    {
      "event": "引用报告发布",
      "date": "2024-06-10"
    }
  ],
  "timeline_conflicts": [
    {
      "problem": "传闻发布时间早于引用报告发布时间",
      "severity": "high"
    }
  ]
}
```

实现重点：

```text
1. 从证据中抽取日期
2. 建立事件时间线
3. 检查旧闻新传、时间倒置、截图时间异常
```

---

## 3.5 Contradiction Agent

输入：

```text
claims + scored_evidence + timeline_conflicts
```

输出：

```json
{
  "contradictions": [
    {
      "type": "因果夸大",
      "description": "传闻将‘存在风险’夸大为‘一定爆炸’",
      "related_claim": "C1"
    }
  ]
}
```

检查类型：

```text
证据冲突
时间冲突
偷换概念
因果倒置
以偏概全
绝对化表达
缺少剂量条件
截图无法溯源
```

推理机制：

```text
简化 ToT
```

例如：

```text
路径 A：传闻完全为真
路径 B：传闻完全为假
路径 C：传闻部分真实但表达夸大
比较三条路径的证据强度
```

---

## 3.6 Red Team Agent

输入：

```text
当前初步结论
```

输出：

```json
{
  "red_team_feedback": [
    "当前结论没有区分正规充电器和劣质充电器",
    "当前结论没有考虑电池老化场景",
    "当前结论对‘一定爆炸’的反驳充分，但对‘存在风险’说明不足"
  ],
  "need_revision": true
}
```

作用：

```text
1. 挑战当前结论
2. 找漏掉的证据
3. 找过度自信的判断
4. 迫使 Verdict Agent 反思修改
```

---

## 3.7 Verdict Agent

输入：

```text
所有证据、评分、矛盾、红队反馈
```

输出：

```json
{
  "verdict": "误导性表述",
  "confidence": 0.82,
  "reasoning_summary": "传闻中关于风险存在的部分有一定基础，但‘一定爆炸’属于绝对化夸大。",
  "claim_results": [
    {
      "claim_id": "C1",
      "result": "部分真实但夸大",
      "confidence": 0.82
    }
  ]
}
```

判定标签：

```text
真实
基本真实
部分真实
误导性表述
缺乏证据
基本不实
虚假信息
```

推理机制：

```text
Reflection
```

流程：

```text
初步判定
→ 接收 Red Team 反馈
→ 反思证据是否充分
→ 必要时回到 Evidence Search Agent
→ 输出最终判定
```

---

## 3.8 Explanation Agent

输入：

```text
verdict + evidence summary
```

输出：

```text
1. 详细考证报告
2. 简短辟谣文案
3. 面向社交媒体的短说明
```

输出格式：

```text
【结论】
【可信度】
【核心依据】
【证据摘要】
【时间线检查】
【存在争议】
【最终建议】
【短版辟谣文案】
```

---

# 4. LangGraph 工作流设计

## 4.1 主流程

```text
START
  ↓
Claim Agent
  ↓
Evidence Search Agent
  ↓
Credibility Agent
  ↓
Timeline Agent
  ↓
Contradiction Agent
  ↓
Verdict Agent 初判
  ↓
Red Team Agent
  ↓
是否需要修正？
  ├── 是 → Evidence Search Agent / Verdict Agent
  └── 否 → Explanation Agent
  ↓
END
```

---

## 4.2 条件跳转逻辑

```text
如果 evidence_pool 为空：
    回到 Evidence Search Agent

如果 credibility_score 平均值 < 0.5：
    回到 Evidence Search Agent

如果 timeline_conflicts 中存在 high：
    进入 Contradiction Agent 强化分析

如果 Red Team Agent 标记 need_revision=True 且 revision_count < 2：
    回到 Evidence Search Agent 或 Verdict Agent

如果 revision_count >= 2：
    强制进入 Explanation Agent
```

这样可以避免无限循环。

---

# 5. State 设计

```python
TruthForgeState = {
    "user_query": str,

    "claims": list,

    "rag_results": list,
    "web_results": list,
    "evidence_pool": list,

    "credibility_scores": dict,
    "timeline_events": list,
    "timeline_conflicts": list,
    "contradictions": list,

    "initial_verdict": dict,
    "red_team_feedback": list,
    "final_verdict": dict,

    "short_report": str,
    "full_report": str,

    "revision_count": int,
    "logs": list
}
```

短期记忆就是这个 State。

每个 Agent 只读自己需要的字段，并写入新的字段。

---

# 6. 长期记忆设计

## 6.1 长期记忆内容

```text
1. 预置真实辟谣案例
2. 常见谣言模板
3. 来源可信度规则
4. 历史处理记录
5. 用户反馈后的修正经验
```

---

## 6.2 建议预置数据

```text
健康类：
- “某食品添加剂一定致癌”
- “熬夜后喝某饮料会猝死”
- “某种普通食品相克会中毒”

科技类：
- “手机整夜充电一定会爆炸”
- “5G 会直接伤害人体”
- “二维码会自动盗取银行卡”

校园生活类：
- “空调长期低温会释放有毒气体”
- “微波炉加热所有塑料盒都会致癌”
- “充电宝放包里一定会自燃”
```

每个案例保存为：

```json
{
  "case_id": "tech_001",
  "title": "手机整夜充电一定会爆炸",
  "category": "科技安全",
  "rumor_pattern": "把低概率风险绝对化",
  "truth": "正规设备通常具有保护机制，但劣质配件和电池损坏会增加风险",
  "key_evidence": [
    "锂电池通常具有过充保护",
    "事故多与劣质充电器、电池损坏、高温环境有关"
  ],
  "verification_strategy": [
    "查询电池安全资料",
    "区分正规使用和异常使用",
    "避免绝对化判断"
  ]
}
```

---

# 7. RAG 数据准备清单

最终 Demo 选什么，就围绕它预下载资料。

如果 Demo 用：

> 手机整夜充电一定会爆炸

建议准备：

```text
1. 锂电池基础安全知识
2. 手机充电保护机制介绍
3. 过充保护、温控保护相关资料
4. 手机爆炸事故常见原因总结
5. 劣质充电器风险资料
6. 常见科技谣言辟谣样例
7. 绝对化谣言模板
```

文档格式建议：

```markdown
# 标题
## 来源
## 主要结论
## 关键事实
## 可用于反驳的说法
## 适用场景
```

---

# 8. 工具实现思路

## 8.1 RAG Tool

功能：

```text
输入 query
输出 top_k 个相关资料片段
```

实现：

```text
1. 加载 data/rag_docs/
2. 文档切分 chunk
3. embedding
4. 存入 Chroma / FAISS
5. query 时返回 top_k
```

返回格式：

```json
[
  {
    "content": "正规锂电池通常具备过充保护机制……",
    "source": "battery_safety.md",
    "score": 0.87
  }
]
```

---

## 8.2 Web Search Tool

功能：

```text
联网搜索权威资料
```

实现方式：

```text
方案 A：SerpAPI
方案 B：DuckDuckGo Search
方案 C：Tavily Search
```

建议：

```text
开发阶段使用 DuckDuckGo Search
演示阶段使用预缓存结果，避免现场网络波动
```

---

## 8.3 Credibility Score Tool

输入：

```json
{
  "source_type": "official",
  "has_original_link": true,
  "is_anonymous": false,
  "publish_date": "recent",
  "cross_source_count": 3
}
```

输出：

```json
{
  "score": 0.91,
  "level": "high",
  "reason": "来源权威、可追溯、被多个独立来源支持"
}
```

评分规则：

```text
官方 / 学术：高
主流媒体 / 事实核查网站：中高
普通自媒体：中低
匿名截图 / 群聊截图：低
```

---

## 8.4 Timeline Check Tool

输入：

```json
[
  {
    "event": "网传截图出现",
    "date": "2024-05-01"
  },
  {
    "event": "引用报告发布",
    "date": "2024-06-10"
  }
]
```

输出：

```json
{
  "conflicts": [
    {
      "type": "date_reverse",
      "description": "网传内容引用了尚未发布的报告"
    }
  ]
}
```

---

# 9. 前端展示设计

用 Streamlit 即可。

## 页面模块

```text
1. 输入区
   - 用户输入传闻
   - 选择 Demo 案例
   - 选择是否联网搜索

2. 过程展示区
   - Claim 拆解结果
   - RAG 证据
   - 搜索证据
   - 可信度评分
   - 时间线检查
   - 红队反馈

3. 最终结果区
   - 总体结论
   - 可信度
   - 详细报告
   - 短版辟谣文案
```

建议加一个流程图式展示：

```text
Claim → Evidence → Credibility → Timeline → Red Team → Verdict
```

---

# 10. 最小可交付版本

优先实现这些：

```text
1. 8 个 Agent 的 Prompt 和函数封装
2. LangGraph 主流程
3. State 短期记忆
4. RAG 本地检索
5. 可信度评分工具
6. 时间线检查工具
7. 长期记忆初始化数据
8. Streamlit 简单界面
9. 一个完整 Demo
```

可以暂缓：

```text
1. 复杂网页解析
2. 多用户系统
3. 登录注册
4. 真实数据库后台
5. 复杂可视化
6. 自动生成图表
```

---

# 11. 推荐实现顺序

```text
第 1 步：确定 Demo 传闻
第 2 步：准备 RAG 文档和长期记忆种子数据
第 3 步：实现 RAG Tool
第 4 步：实现可信度评分工具
第 5 步：实现时间线检查工具
第 6 步：写 8 个 Agent Prompt
第 7 步：写 LangGraph State
第 8 步：搭建 LangGraph 流程
第 9 步：接入 Streamlit
第 10 步：跑完整 Demo
第 11 步：保存运行日志
第 12 步：写实验报告
```

---

# 12. 报告中可以强调的创新点

```text
1. 从“单轮问答”升级为“多阶段事实核查工作流”
2. 引入红队 Agent，主动挑战系统初判
3. 引入时间线检查工具，识别旧闻新传和时间倒置
4. 引入可信度评分工具，而不是简单相信搜索结果
5. 结合短期工作记忆和长期谣言案例记忆
6. 使用 Reflection 机制修正初步判定
7. 使用 ReAct 机制完成动态证据检索
```

---

# 13. 最终 Demo 推荐

最好选这个：

```text
网传手机整夜充电一定会爆炸，是真的吗？
```

最终展示重点：

```text
Claim Agent：
拆出“整夜充电”“一定爆炸”“充电风险”三个 claim

Evidence Agent：
检索到正规设备有保护机制，但劣质充电器和电池老化有风险

Credibility Agent：
官方/技术资料评分高，匿名短视频截图评分低

Contradiction Agent：
指出“存在风险”不等于“一定爆炸”

Red Team Agent：
指出仍需补充劣质配件和高温环境条件

Verdict Agent：
修正为“误导性表述”

Explanation Agent：
生成详细报告和短版辟谣文案
```

这个 Demo 安全、直观、好解释，也非常适合课堂展示。
