# TruthForge

TruthForge 是一个面向互联网传闻的多智能体事实核查系统。它以 LangGraph 编排 Claim、Evidence、Credibility、Timeline、Contradiction、Verdict、Red Team 与 Explanation 八个 Agent，并通过有界 ReAct 检索、Reflection 审核、Evidence Registry 与 Citation Guard 形成可追溯报告。

[项目主页](docs/index.html) · [设计说明](docs/design.md) · [实施进度](docs/implementation-progress.md)

## 安装

所有应用、测试和脚本都从仓库根目录运行，并使用 Conda：

```bash
conda env create -f environment.yml
conda activate truthforge
```

复制 `.env.example` 为 `.env` 并按需设置模型供应商配置。没有 API key 时可使用离线的 `--fake-model` 与 `--search-mode cache` 完整运行测试与 Demo。

## 初始化与运行

```bash
conda run -n truthforge python scripts/init_data.py
conda run -n truthforge python main.py --case battery_overnight --search-mode cache --fake-model
```

启动 Streamlit 界面：

```bash
conda run -n truthforge streamlit run app.py
```

Streamlit 默认选择联网搜索和已配置的大模型；开始核查前不会发起外部请求。需要离线可复现运行时，选择缓存搜索并开启“离线确定性模型（仅测试/演示）”。CLI 中的 `cache`、`live` 与 `auto` 模式保持可用：`cache` 只读取受控缓存，`live` 只调用 provider，`auto` 优先运行时缓存并在缺失时联网写回快照。

## 离线验证与消融

```bash
conda run -n truthforge python scripts/verify_corpus.py
conda run -n truthforge ruff check .
conda run -n truthforge pytest -q
conda run -n truthforge python scripts/run_eval.py
```

`run_eval.py` 在固定 fake-model/cache 条件下运行 6 条冻结案例和 4 个 profile：`full`、`no_reflection`、`no_memory` 与 `single_agent`。结果写入 `outputs/eval/`：每个 profile 的 JSON、`summary.csv` 和带 prompt/config/manifest 哈希、Python 版本与 Git revision 的 `metadata.json`。

该评测用于确定性回归与架构对比，不构成真实模型、联网搜索或真实世界泛化能力的结论。`single_agent` 接收固定的 RAG 与缓存 Web 预检索输入；其他 profile 保持 RAG-first 的有界动态检索。对 `缺乏证据` 案例，事实覆盖率记为不适用而不是满分。

## 运行产物与证据边界

- `data/source_manifest.yaml` 是受控语料的权威注册表；`data/source_snapshots/` 的哈希由 `verify_corpus.py` 校验。
- `data/runtime/` 保存可再生的向量索引、checkpoint、case memory、运行时搜索缓存和 live snapshots。
- `outputs/logs/`、`outputs/reports/` 与 `outputs/eval/` 保存运行日志、用户报告和消融产物。
- Citation Guard 只允许已注册、有效且具有哈希匹配本地快照的 evidence 支持报告结论；snippet-only 结果不能独立支撑确定性判断。

## 发布前验证

```bash
conda run -n truthforge python scripts/verify_release.py
conda run -n truthforge python scripts/verify_submission.py /path/to/submission.zip
```

`verify_release.py` 运行语料校验、Ruff、pytest、离线主 Demo 与 6×4 评测，并将摘要写入 `outputs/release_validation.json`。`verify_submission.py` 校验最终 ZIP 仅含 `code/` 与 `实验报告.pdf`、拒绝 `.env`/私钥/缓存与运行产物/本机绝对路径，并重新校验压缩包内受控 source snapshots 的 manifest 哈希。

仓库根目录是开发与运行根目录；提交压缩包则刻意保留课程要求的 `code/` 包装层。打包时将根目录应用文件复制到临时目录的 `code/`，排除 `.env`、`data/runtime/`、`outputs/`、缓存和 `artifacts/`，再与 `实验报告.pdf` 一起压缩并运行提交校验。
