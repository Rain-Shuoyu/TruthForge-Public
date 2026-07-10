# TruthForge

TruthForge 是一个面向互联网传闻的多智能体事实核查系统。它以 LangGraph 编排 Claim、Evidence、Credibility、Timeline、Contradiction、Verdict、Red Team 与 Explanation 八个 Agent，并通过有界 ReAct 检索和 Reflection 审核形成可追溯报告。

## 安装

```bash
cd code
conda env create -f environment.yml
conda activate truthforge
```

复制 `.env.example` 为 `.env` 并按需设置模型供应商配置。没有 API key 时可使用离线的 `--fake-model` 与 `--search-mode cache` 跑通测试与 Demo。

## 初始化与运行

```bash
conda run -n truthforge python scripts/init_data.py
conda run -n truthforge python main.py --case battery_overnight --search-mode cache --fake-model
```

启动界面：

```bash
conda run -n truthforge streamlit run app.py
```

## 验证

```bash
conda run -n truthforge ruff check .
conda run -n truthforge pytest -q
```

运行日志、结构化结果和 Markdown 报告分别保存至 `outputs/logs/` 与 `outputs/reports/`。运行时数据库保存在 `data/runtime/`，不会提交 API key。
