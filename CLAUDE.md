# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Working directory and environment

The repository root is the Python application root; run application, test, and quality commands there. Use the Conda environment, never a `venv`:

```bash
conda env create -f environment.yml
conda run -n truthforge python scripts/init_data.py
```

`--fake-model --search-mode cache` is the reproducible offline path and needs no API keys. For a live model or search, copy `.env.example` to `.env` and configure the OpenAI-compatible endpoint/model and, for cache misses, `TAVILY_API_KEY`.

## Commands

```bash
# Offline demo / CLI run
conda run -n truthforge python main.py --case battery_overnight --search-mode cache --fake-model
conda run -n truthforge python main.py --query "待核查的主张" --search-mode cache --fake-model --json

# Streamlit and Textual UIs
conda run -n truthforge streamlit run app.py
conda run --no-capture-output -n truthforge python tui.py

# Lint and tests
conda run -n truthforge ruff check .
conda run -n truthforge pytest -q
conda run -n truthforge pytest -q tests/unit/test_citation_guard.py
conda run -n truthforge pytest -q tests/unit/test_citation_guard.py::test_guard_rejects_unknown_evidence_id

# Corpus and evaluation checks
conda run -n truthforge python scripts/verify_corpus.py
conda run -n truthforge python scripts/run_eval.py
conda run -n truthforge python scripts/run_eval.py --profile full
conda run -n truthforge python scripts/verify_submission.py /path/to/submission.zip
```

Commands that initialize data, run the graph, evaluate, or test integration flows can update `data/runtime/` and `outputs/`. Generated reports are written to `outputs/reports/`; audit logs are JSONL in `outputs/logs/`.

## Architecture

TruthForge is a LangGraph-orchestrated, multi-agent verifier for internet claims. `main.py` is the programmatic/CLI entrypoint: it loads settings, initializes the local data stores, constructs dependencies, invokes the graph with a SQLite checkpointer, and persists JSON and Markdown results. `app.py` is a Streamlit shell and `tui.py` is a Textual terminal frontend around `main.run()`.

`truthforge/graph/builder.py` is the workflow assembly and the best starting point for behavior changes. The full graph flows through:

```
initialize → claim decomposition → case-memory recall → bounded evidence loop
→ credibility → timeline → contradiction → verdict → red-team revision
→ explanation → citation validation → formatter → case-memory commit
```

The evidence loop is deliberately RAG-first. It retrieves from manifest-backed stored source snapshots, then may use cached or live web search only when needed and within configured per-claim limits. Live evidence is extracted and stored as a snapshot before it can support a conclusion. Red-team issues can route back to evidence or verdict, capped by the revision limit. Citation failures receive one explanation repair; unresolved invalid citations downgrade the related claim to `缺乏证据`.

`single_agent` is an ablation profile with a separate short path (`baseline_claim → baseline → citation guard → formatter`). Other profiles in `truthforge/services/run_profiles.py` disable reflection or case memory for evaluation comparisons.

## Boundaries and data contracts

- `truthforge/models/domain.py` defines the Pydantic contracts shared by agents, tools, services, and reports. `truthforge/models/state.py` defines the LangGraph state and run options. Preserve evidence/source IDs and schema invariants across graph-node updates.
- `truthforge/agents/` holds the role-specific structured model calls. `agents/base.py` provides audited, Pydantic-validated calls with one schema-retry; agent prompt text and versions are in `config/agent_prompts.yaml`.
- `truthforge/tools/` provides retrieval, web search, extraction, deterministic source credibility scoring, and timeline extraction. `truthforge/services/` contains configuration, model adapters, evidence registration, confidence, citation validation, reporting, profiles, and live snapshot persistence.
- `EvidenceRegistry` is the canonical source/evidence ID and validity boundary. `CitationGuard` permits report citations only for registered, valid evidence with a stored snapshot whose hash matches the file. Do not bypass these two checks when changing retrieval or reporting.
- Short-term execution state is LangGraph SQLite checkpoint data; long-term verified-case memory combines SQLite and Chroma. Both live under `data/runtime/`.

## Curated corpus and evaluation

`data/source_manifest.yaml` is the authoritative curated-source registry. It maps source metadata and fact IDs to hash-verified files in `data/source_snapshots/`, which `RagTool` indexes; do not treat `data/rag_docs/` as the indexed source of truth. Use `scripts/verify_corpus.py` after changing snapshots or the manifest.

`config/demo_cases.yaml` supplies reproducible demos and source allowlists. `data/search_cache/demo_searches.json` is deterministic cached web-search input. `data/eval_cases/frozen_cases.json` plus `scripts/run_eval.py` evaluates the four profiles (`full`, `no_reflection`, `no_memory`, `single_agent`) against frozen expectations and writes results to `outputs/eval/`.

Tests are organized by scope under `tests/unit/`, `tests/integration/`, and `tests/e2e/`. They use fake-model/cache fixtures for deterministic full-graph coverage; do not require live APIs for the normal test suite.

## Configuration

`truthforge/services/config.py` merges `config/model_config.yaml` with `TRUTHFORGE_*` environment overrides and loads `.env` from the repository root. `pyproject.toml` targets Python 3.11; Ruff selects `E`, `F`, `I`, and `UP` (line length 100, with `E501` ignored).
