"""Streamlit rendering for an auditable TruthForge run."""

from __future__ import annotations

import inspect
import json
import queue
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import streamlit as st

from main import run
from truthforge.models import ReviewDecision
from truthforge.paths import OUTPUTS_DIR, REPOSITORY_ROOT
from truthforge.services.review_packet import (
    build_review_packet,
    load_review_decisions,
    read_run_events,
    safe_snapshot_text,
    save_review_decisions,
)

ReviewResult = dict[str, Any]
Runner = Callable[..., ReviewResult]


def render_app(
    *,
    runner: Runner = run,
    code_root: Path = REPOSITORY_ROOT,
    log_dir: Path = OUTPUTS_DIR / "logs",
    reviews_dir: Path = OUTPUTS_DIR / "reviews",
) -> None:
    st.set_page_config(page_title="TruthForge", page_icon="TF", layout="wide")
    st.title("TruthForge")
    st.caption("多智能体互联网事件考证与人工复核工作台")
    _initialize_session_state()

    query = st.text_area("输入待核查传闻", height=100, key="run_query")
    controls = st.columns(2)
    search_mode = controls[0].selectbox(
        "搜索模式",
        ["live", "auto", "cache", "off"],
        key="run_search",
        help="live 使用联网搜索；需要已配置搜索服务，运行时间和成本会更高。",
    )
    fake_model = controls[1].checkbox(
        "离线确定性模型（仅测试/演示）",
        value=False,
        key="run_fake_model",
        help="关闭后使用配置的大模型；开启后不调用大模型，适合离线可复现测试。",
    )

    if st.button("开始核查", type="primary", disabled=not query.strip(), key="run_submit"):
        result = _run_with_progress(
            runner,
            query,
            case_key=None,
            search_mode=search_mode,
            fake_model=fake_model,
        )
        if result is not None:
            st.session_state["review_result"] = result

    result = st.session_state.get("review_result")
    if not result:
        st.info("运行一次核查后，可在这里检查证据链、时间线、运行事件和人工复核意见。")
        return

    run_id = str(result.get("run_id", ""))
    events = read_run_events(log_dir, run_id)
    packet = build_review_packet(result, events)
    reviews = load_review_decisions(reviews_dir, run_id)
    _render_summary(result)

    overview_tab, trace_tab, evidence_tab, events_tab, review_tab, export_tab = st.tabs(
        ["核查结论", "核查链路", "证据检查器", "运行事件", "人工复核", "导出"]
    )
    with overview_tab:
        _render_overview(result, packet)
    with trace_tab:
        _render_claim_traces(packet)
    with evidence_tab:
        _render_evidence_inspector(result, packet, code_root)
    with events_tab:
        _render_events(packet["events"])
    with review_tab:
        _render_review_queue(result, packet, reviews, reviews_dir)
    with export_tab:
        _render_exports(result, packet)


def _initialize_session_state() -> None:
    st.session_state.setdefault("review_result", None)


def _runner_accepts_event_callback(runner: Runner) -> bool:
    parameters = inspect.signature(runner).parameters.values()
    return any(
        parameter.name == "event_callback"
        or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _progress_update(event: dict[str, Any], progress: int) -> tuple[int, str] | None:
    if event.get("status") == "error":
        target = event.get("agent_id") or event.get("tool_name") or event.get("node") or "当前步骤"
        return progress, f"{target} 执行遇到问题，正在使用安全回退"

    event_type = event.get("event_type")
    node = event.get("node")
    agent_id = event.get("agent_id")
    tool_name = event.get("tool_name")
    route_reason = event.get("route_reason")

    if event_type == "route" and route_reason:
        revision_messages = {
            "red_team": "红队正在决定是否需要补证或复核裁决",
            "citation_guard": "正在校验最终引用与快照哈希",
        }
        return max(progress, 45), revision_messages.get(str(node), str(route_reason))

    if event_type == "tool_call":
        tool_messages = {
            "case_memory_search": "检索已验证案例记忆",
            "rag_search": "检索本地可验证语料",
            "web_search": "联网搜索补充来源",
            "text_extract": "提取网页正文并保存可追溯快照",
        }
        if tool_name in tool_messages:
            return max(progress, 20), tool_messages[tool_name]

    if event_type == "tool_result" and tool_name == "case_memory_upsert":
        return max(progress, 95), "写入已验证案例记忆"

    if event_type != "agent_start":
        return None

    agent_messages = {
        "claim": (10, "拆解待核查主张"),
        "evidence": (20, "规划并执行证据检索"),
        "credibility": (55, "评估来源可信度"),
        "timeline": (63, "核对证据时间线"),
        "contradiction": (70, "检查证据冲突与矛盾"),
        "verdict": (76, "生成或复核裁决"),
        "red_team": (82, "红队挑战当前结论"),
        "explanation": (88, "生成带证据边界的可读说明"),
    }
    if agent_id in agent_messages:
        milestone, message = agent_messages[agent_id]
        return max(progress, milestone), message
    return None


def _run_with_progress(
    runner: Runner,
    query: str,
    *,
    case_key: str | None,
    search_mode: str,
    fake_model: bool,
) -> ReviewResult | None:
    updates: queue.Queue[tuple[str, object]] = queue.Queue()

    def emit_event(event: dict[str, Any]) -> None:
        updates.put(("event", event))

    def execute() -> None:
        kwargs: dict[str, object] = {
            "case_key": case_key,
            "search_mode": search_mode,
            "fake_model": fake_model,
        }
        if _runner_accepts_event_callback(runner):
            kwargs["event_callback"] = emit_event
        try:
            updates.put(("result", runner(query, **kwargs)))
        except Exception as error:
            updates.put(("error", error))

    worker = threading.Thread(target=execute, daemon=True)
    worker.start()
    progress_value = 5
    messages = ["正在初始化多智能体核查"]
    progress_bar = st.progress(progress_value, text=messages[-1])
    result: ReviewResult | None = None

    with st.status(messages[-1], expanded=True) as status:
        activity = st.empty()
        while worker.is_alive() or not updates.empty():
            try:
                kind, payload = updates.get(timeout=0.1)
            except queue.Empty:
                continue
            if kind == "event" and isinstance(payload, dict):
                update = _progress_update(payload, progress_value)
                if update is None:
                    continue
                progress_value, message = update
                if message != messages[-1]:
                    messages = [*messages[-5:], message]
                progress_bar.progress(progress_value, text=message)
                status.update(label=message, state="running", expanded=True)
                activity.markdown("\n".join(f"- {item}" for item in messages))
            elif kind == "result" and isinstance(payload, dict):
                result = payload
            elif kind == "error" and isinstance(payload, Exception):
                progress_bar.empty()
                status.update(label="核查未完成", state="error", expanded=True)
                st.error(f"核查运行失败：{type(payload).__name__}")
                return None

        if result is None:
            progress_bar.empty()
            status.update(label="核查未完成", state="error", expanded=True)
            st.error("核查线程未返回结果。")
            return None
        progress_bar.progress(100, text="核查完成")
        activity.markdown("\n".join(f"- {item}" for item in [*messages[-4:], "核查完成"]))
        status.update(label="核查完成", state="complete", expanded=False)
    return result


def _render_summary(result: ReviewResult) -> None:
    verdict = result.get("final_verdict", {})
    valid_evidence = [
        item for item in result.get("evidence_pool", []) if item.get("status") == "valid"
    ]
    groups = {item.get("independence_group") or item.get("source_id") for item in valid_evidence}
    columns = st.columns(6)
    columns[0].metric("总体结论", verdict.get("label", "—"))
    columns[1].metric("置信度", _score(verdict.get("confidence")))
    columns[2].metric(
        "引用安全",
        "通过" if result.get("citation_guard_passed") else "未通过",
        help="通过表示最终引用、证据和快照哈希均可验证，不等同于结论绝对正确。",
    )
    columns[3].metric("有效证据", len(valid_evidence))
    columns[4].metric("独立来源", len(groups), help="按来源独立性分组，避免把同源转述重复计数。")
    columns[5].metric("时间冲突", len(result.get("timeline_conflicts", [])))
    st.caption(
        f"运行 ID：{result.get('run_id', '—')} · 修订次数：{result.get('revision_count', 0)} · "
        f"红队问题：{len(result.get('red_team_issues', []))}"
    )


def _render_overview(result: ReviewResult, packet: dict[str, Any]) -> None:
    verdict = packet["verdict"]
    claims = {item.get("id"): item for item in packet["claims"]}
    unresolved_red_team = [
        item for item in packet["red_team_issues"] if item.get("resolution") != "addressed"
    ]
    missing_evidence = [
        missing
        for item in verdict.get("claim_results", [])
        for missing in item.get("missing_evidence", [])
        if missing
    ]
    st.subheader(f"{verdict.get('label', '—')} · 置信度 {_score(verdict.get('confidence'))}")
    st.caption("结论由最终可引用证据、时间线和红队复核共同约束。")
    summary_columns = st.columns(4)
    summary_columns[0].metric("最终引用", sum(len(item.get("evidence_ids", [])) for item in verdict.get("claim_results", [])))
    summary_columns[1].metric("待补证据", len(set(missing_evidence)))
    summary_columns[2].metric("未解决红队问题", len(unresolved_red_team))
    summary_columns[3].metric("时间冲突", len(packet["timeline_conflicts"]))

    st.subheader("主张裁决")
    for item in verdict.get("claim_results", []):
        claim = claims.get(item.get("claim_id"), {})
        with st.container(border=True):
            st.markdown(f"**{claim.get('text', item.get('claim_id', '—'))}**")
            st.caption(
                f"{item.get('label', '—')} · 置信度 {_score(item.get('confidence'))} · "
                f"引用：{', '.join(item.get('evidence_ids', [])) or '—'}"
            )
            st.write(item.get("rationale", "—"))
            if item.get("missing_evidence"):
                st.caption(f"仍待补充：{'；'.join(item['missing_evidence'])}")

    with st.expander("查看完整考证报告", expanded=True):
        st.markdown(str(result.get("full_report") or "尚未生成完整报告。"))

    citation = packet["citation"]
    if citation["errors"]:
        st.error("CitationGuard 报告了以下问题。")
        _render_table(citation["errors"])
    else:
        st.success("最终引用通过 CitationGuard 安全校验。")
        st.caption(citation["meaning"])

    with st.expander("审计细节", expanded=False):
        retrieval = packet["retrieval"]
        retrieval_rows = [
            {
                "主张": claim_id,
                "最后操作": outcome.get("last_attempt", {}).get("action", "—"),
                "结果": outcome.get("last_attempt", {}).get("status", "—"),
                "原因": outcome.get("last_attempt", {}).get("error_code") or "—",
                "强制补证": outcome.get("last_attempt", {}).get("forced", False),
            }
            for claim_id, outcome in retrieval["outcomes"].items()
            if isinstance(outcome, dict)
        ]
        if retrieval_rows:
            st.markdown("**检索质量**")
            _render_table(retrieval_rows)
        candidates = retrieval["candidates"]
        if candidates:
            st.markdown("**检索候选审计**")
            _render_table(
                [
                    {
                        "主张": item.get("claim_id", "—"),
                        "阶段": item.get("stage", "—"),
                        "来源": item.get("title") or item.get("source_id", "—"),
                        "定位": item.get("locator", "—"),
                        "预筛选原因": item.get("retrieval_reason") or "—",
                    }
                    for item in candidates
                ]
            )
            st.caption("候选记录只用于复核检索覆盖与准入决定，不能作为最终证据或引用。")
        admissions = retrieval["semantic_admissions"]
        if admissions:
            st.markdown("**语义证据准入**")
            _render_table(
                [
                    {
                        "主张": item.get("claim_id", "—"),
                        "来源": item.get("source_id", "—"),
                        "阶段": item.get("stage", "—"),
                        "决定": item.get("decision", "—"),
                        "覆盖": "；".join(item.get("covered_claim_elements", [])) or "—",
                        "缺失": "；".join(item.get("missing_claim_elements", [])) or "—",
                        "原因": item.get("reason", "—"),
                    }
                    for item in admissions
                ]
            )
            st.caption(retrieval["meaning"])
        if retrieval["forced_outcomes"]:
            st.caption(f"红队强制补证结果：{retrieval['forced_outcomes']}")
        if packet["warnings"] or packet["tool_errors"]:
            st.markdown("**运行警告**")
            _render_table([{"警告": item} for item in [*packet["warnings"], *packet["tool_errors"]]])


def _render_claim_traces(packet: dict[str, Any]) -> None:
    evidence_by_claim: dict[str, list[dict[str, Any]]] = {}
    for row in packet["evidence"]:
        evidence_by_claim.setdefault(str(row["evidence"].get("claim_id")), []).append(row)
    verdicts = {
        item.get("claim_id"): item for item in packet["verdict"].get("claim_results", [])
    }
    for claim in packet["claims"]:
        claim_id = str(claim.get("id"))
        with st.expander(f"{claim_id} · {claim.get('text', '—')}", expanded=False):
            st.markdown("**检索决策**")
            actions = [
                item for item in packet["evidence_actions"] if item.get("claim_id") == claim_id
            ]
            _render_table(actions or [{"状态": "没有记录检索决策"}])
            st.markdown("**已注册证据**")
            rows = evidence_by_claim.get(claim_id, [])
            if rows:
                _render_table(
                    [
                        {
                            "证据": item["evidence"].get("id"),
                            "状态": item["evidence"].get("status"),
                            "立场": item["evidence"].get("stance"),
                            "来源": item["source"].get("title"),
                            "独立来源组": item["source"].get("independence_group"),
                            "可引用": item["citation_allowed"],
                        }
                        for item in rows
                    ]
                )
            else:
                st.info("没有注册证据。")
            _render_claim_analysis(packet, claim_id)
            st.markdown("**主张裁决**")
            st.json(verdicts.get(claim_id, {"状态": "没有主张级裁决"}), expanded=False)


def _render_claim_analysis(packet: dict[str, Any], claim_id: str) -> None:
    sections = {
        "时间事件": [item for item in packet["timeline_events"] if item.get("claim_id") == claim_id],
        "时间冲突": [item for item in packet["timeline_conflicts"] if item.get("claim_id") == claim_id],
        "逻辑矛盾": [item for item in packet["contradictions"] if item.get("claim_id") == claim_id],
        "红队问题": [
            {
                "类别": item.get("category", "—"),
                "问题": item.get("description", "—"),
                "严重性": item.get("severity", "—"),
                "建议回路": item.get("recommended_route", "—"),
                "处置": item.get("resolution", "pending"),
                "处置原因": item.get("resolution_reason") or "—",
            }
            for item in packet["red_team_issues"]
            if item.get("claim_id") in {None, claim_id}
        ],
    }
    for title, items in sections.items():
        st.markdown(f"**{title}**")
        if items:
            _render_table(items)
        else:
            st.caption("无")


def _render_evidence_inspector(
    result: ReviewResult, packet: dict[str, Any], code_root: Path
) -> None:
    evidence_rows = packet["evidence"]
    if not evidence_rows:
        st.info("本次运行没有注册证据。")
        return
    rows_by_id = {str(item["evidence"].get("id")): item for item in evidence_rows}
    evidence_id = st.selectbox(
        "选择证据",
        options=list(rows_by_id),
        format_func=lambda value: _evidence_label(rows_by_id[value]),
        key="inspect_evidence_id",
    )
    row = rows_by_id[evidence_id]
    evidence = row["evidence"]
    source = row["source"]
    left, right = st.columns(2)
    with left:
        st.subheader("证据")
        st.json(
            {
                key: evidence.get(key)
                for key in (
                    "id",
                    "claim_id",
                    "stance",
                    "status",
                    "directness",
                    "relevance",
                    "extraction_method",
                    "independence_group",
                    "temporal_observation_ids",
                )
            },
            expanded=False,
        )
        st.markdown("**摘录**")
        st.code(str(evidence.get("quote") or "无证据摘录。"), language=None)
    with right:
        st.subheader("来源与溯源")
        st.json(source, expanded=False)
        st.caption(f"CitationGuard 可引用：{'是' if row['citation_allowed'] else '否'}")
    snapshot = safe_snapshot_text(code_root, source)
    with st.expander("已验证快照预览", expanded=False):
        if snapshot is None:
            st.caption("快照不可用：缺失、路径不受信任或内容哈希不匹配。")
        else:
            st.code(snapshot, language="markdown")


def _render_events(events: list[dict[str, Any]]) -> None:
    if not events:
        st.info("没有可读取的运行事件；离线导入或历史结果可能未包含本地 JSONL 日志。")
        return
    rows = [
        {
            "时间": event.get("timestamp"),
            "节点": event.get("node"),
            "类型": event.get("event_type"),
            "状态": event.get("status"),
            "Agent": event.get("agent_id"),
            "工具": event.get("tool_name"),
            "路由原因": event.get("route_reason"),
            "输入": ", ".join(event.get("input_refs", [])),
            "输出": ", ".join(event.get("output_refs", [])),
            "延迟 ms": event.get("latency_ms"),
        }
        for event in events
    ]
    _render_table(rows)


def _render_review_queue(
    result: ReviewResult,
    packet: dict[str, Any],
    reviews: list[ReviewDecision],
    reviews_dir: Path,
) -> None:
    run_id = str(result.get("run_id", ""))
    targets = _review_targets(packet)
    if not targets:
        st.info("当前运行没有可供复核的对象。")
        return
    with st.form("review_decision_form", clear_on_submit=True):
        target_type = st.selectbox(
            "复核对象类型", options=list(targets), key="review_target_type"
        )
        target_id = st.selectbox("复核对象", options=targets[target_type], key="review_target_id")
        decision = st.selectbox(
            "复核结论",
            options=[
                "confirmed",
                "needs_evidence",
                "same_origin",
                "date_uncertain",
                "request_downgrade",
            ],
            format_func=lambda value: {
                "confirmed": "确认无误",
                "needs_evidence": "需要补充证据",
                "same_origin": "疑似同源材料",
                "date_uncertain": "日期不确定",
                "request_downgrade": "建议降级结论",
            }[value],
        )
        note = st.text_area("复核备注", key="review_note")
        submitted = st.form_submit_button("保存复核意见", key="save_review_decision")
    if submitted:
        if not note.strip():
            st.error("复核备注不能为空。")
        else:
            try:
                review = ReviewDecision(
                    id=str(uuid.uuid4()),
                    run_id=run_id,
                    target_type=target_type,
                    target_id=target_id,
                    decision=decision,
                    note=note.strip(),
                )
                save_review_decisions(reviews_dir, run_id, [*reviews, review])
            except ValueError as error:
                st.error(f"无法保存复核意见：{error}")
            else:
                reviews = [*reviews, review]
                st.success("复核意见已单独保存；本次运行的证据、引用和裁决未被修改。")
    st.subheader("已保存复核意见")
    if reviews:
        _render_table([item.model_dump(mode="json") for item in reviews])
    else:
        st.caption("尚无人工复核意见。")


def _render_exports(result: ReviewResult, packet: dict[str, Any]) -> None:
    st.caption("导出内容不包含环境变量、API 密钥或未通过哈希校验的快照正文。")
    st.download_button(
        "下载结构化运行结果 JSON",
        data=_json_export(result),
        file_name=f"truthforge-run-{result.get('run_id', 'result')}.json",
        mime="application/json",
        key="download_result",
    )
    st.download_button(
        "下载人工复核包 JSON",
        data=_json_export(packet),
        file_name=f"truthforge-review-{result.get('run_id', 'packet')}.json",
        mime="application/json",
        key="download_review_packet",
    )
    st.download_button(
        "下载 Markdown 报告",
        data=str(result.get("full_report") or ""),
        file_name=f"truthforge-report-{result.get('run_id', 'report')}.md",
        mime="text/markdown",
        key="download_report",
    )


def _json_export(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _render_table(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    headers = list(dict.fromkeys(key for row in rows for key in row))
    table_rows = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *[
            "| " + " | ".join(_table_value(row.get(header)) for header in headers) + " |"
            for row in rows
        ],
    ]
    st.markdown("\n".join(table_rows))


def _table_value(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    return text.replace("|", "\\|").replace("\n", "<br>")


def _review_targets(packet: dict[str, Any]) -> dict[str, list[str]]:
    sources = {
        str(item["source"].get("id")) for item in packet["evidence"] if item["source"].get("id")
    }
    targets = {
        "claim": [str(item.get("id")) for item in packet["claims"] if item.get("id")],
        "evidence": [str(item["evidence"].get("id")) for item in packet["evidence"]],
        "source": sorted(sources),
        "citation": [
            str(item.get("conclusion_id"))
            for item in packet["key_conclusions"]
            if item.get("conclusion_id")
        ],
        "date": [str(item.get("id")) for item in packet["timeline_events"] if item.get("id")],
    }
    return {target_type: values for target_type, values in targets.items() if values}


def _evidence_label(row: dict[str, Any]) -> str:
    evidence = row["evidence"]
    source = row["source"]
    return f"{evidence.get('id')} · {source.get('title') or evidence.get('source_id')}"


def _score(value: object) -> str:
    return f"{float(value):.2f}" if value is not None else "—"


def main() -> None:
    render_app()


if __name__ == "__main__":
    main()
