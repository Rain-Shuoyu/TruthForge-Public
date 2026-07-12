"""Retrieval and evidence-registration graph nodes."""

from __future__ import annotations

from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.graph.nodes.fallbacks import fallback_verdict
from truthforge.models.domain import KeyConclusion, Source
from truthforge.models.state import TruthForgeState
from truthforge.tools.vector import tokenize


def _emit_tool_events(deps: GraphDependencies, *, node: str, claim_id: str, result) -> None:
    deps.logger.emit(
        "tool_call",
        node=node,
        tool_name=result.tool_name,
        input_refs=[claim_id],
        message=result.input_summary,
    )
    deps.logger.emit(
        "tool_result",
        node=node,
        tool_name=result.tool_name,
        output_refs=[item.source.id for item in result.items],
        latency_ms=result.duration_ms,
        status="ok" if result.status != "error" else "error",
        message=result.error_code,
    )


def _append_registered(evidence, registered) -> None:
    if registered.id not in {entry.id for entry in evidence}:
        evidence.append(registered)


def make_baseline_node(deps: GraphDependencies):
    def baseline_node(state: TruthForgeState) -> dict[str, Any]:
        claim = state["claims"][0]
        allowed_source_ids = (
            set(state["run_options"]["allowed_source_ids"])
            if state["run_options"].get("allowed_source_ids") is not None
            else None
        )
        rag_result = deps.rag_tool.search(
            claim.text,
            top_k=state["run_options"]["rag_top_k"],
            allowed_source_ids=allowed_source_ids,
        )
        _emit_tool_events(deps, node="baseline", claim_id=claim.id, result=rag_result)
        web_result = deps.web_tool.search(
            claim.text,
            mode=state["run_options"]["search_mode"],
            cache_key=state["run_options"].get("case_key"),
        )
        _emit_tool_events(deps, node="baseline", claim_id=claim.id, result=web_result)
        sources: dict[str, Source] = {}
        evidence = []
        for item in rag_result.items:
            source, registered = deps.evidence_registry.register(
                claim.id,
                item,
                tool_call_id=rag_result.tool_call_id,
                extraction_method="rag",
            )
            sources[source.id] = source
            evidence.append(registered)
        for item in web_result.items:
            source, registered = deps.evidence_registry.register(
                claim.id,
                item,
                tool_call_id=web_result.tool_call_id,
                extraction_method="web_search",
            )
            sources[source.id] = source
            _append_registered(evidence, registered)
        assessments = [
            deps.credibility_tool.assess(item.id, sources[item.source_id]) for item in evidence
        ]
        try:
            verdict = deps.baseline_agent.decide(
                state["user_query"],
                evidence,
                assessments,
                fake_model=state["run_options"]["fake_model"],
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="baseline",
                agent_id="baseline",
                route_reason="baseline agent failed; downgrade to insufficient evidence",
                status="error",
                message=type(error).__name__,
            )
            verdict = fallback_verdict([claim])
            warnings = [*state.get("warnings", []), f"baseline:{type(error).__name__}"]
        else:
            warnings = state.get("warnings", [])
        conclusions = [
            KeyConclusion(
                conclusion_id="K001",
                claim_id=result.claim_id,
                text=result.rationale,
                evidence_ids=result.evidence_ids,
                support_status="supported" if result.evidence_ids else "insufficient_evidence",
            )
            for result in verdict.claim_results
        ]
        return {
            "sources": sources,
            "evidence_pool": evidence,
            "credibility_assessments": assessments,
            "claims": [claim],
            "initial_verdict": verdict,
            "final_verdict": verdict,
            "key_conclusions": conclusions,
            "evidence_finished_claim_ids": [claim.id],
            "warnings": warnings,
        }

    return baseline_node


def make_memory_node(deps: GraphDependencies):
    def memory_node(state: TruthForgeState) -> dict[str, Any]:
        if not state["run_options"].get("enable_case_memory", True):
            deps.logger.emit(
                "route",
                node="memory_recall",
                route_reason="case memory disabled by run profile",
            )
            return {"memory_hits": []}
        hits = deps.memory_tool.search(
            state["user_query"], limit=state["run_options"]["memory_top_k"]
        )
        deps.logger.emit(
            "tool_result",
            node="memory_recall",
            tool_name="case_memory_search",
            input_refs=["user_query"],
            output_refs=[hit.memory_id for hit in hits],
            memory_ids=[hit.memory_id for hit in hits],
        )
        return {"memory_hits": hits}

    return memory_node


def make_evidence_node(deps: GraphDependencies):
    def evidence_node(state: TruthForgeState) -> dict[str, Any]:
        claims = state["claims"]
        finished = set(state.get("evidence_finished_claim_ids", []))
        forced = set(state.get("forced_evidence_claim_ids", []))
        claim = next(
            (item for item in claims if item.id not in finished or item.id in forced),
            None,
        )
        if claim is None:
            return {}
        existing = [item for item in state.get("evidence_pool", []) if item.claim_id == claim.id]
        has_rag = any(item.extraction_method == "rag" for item in existing)
        rag_searched = state.get("search_steps", {}).get(claim.id, 0) > 0
        has_web = any(item.extraction_method == "web_search" for item in existing)
        rag_evidence_sufficient = claim.id not in forced and any(
            item.extraction_method == "rag" and item.relevance >= 0.5 and item.directness >= 0.65
            for item in existing
        )
        try:
            action = deps.evidence_agent.plan(
                claim,
                has_rag_evidence=has_rag,
                rag_searched=rag_searched,
                has_web_evidence=has_web,
                rag_evidence_sufficient=rag_evidence_sufficient,
                web_calls=state.get("web_calls", {}).get(claim.id, 0),
                max_web_calls=state["run_options"]["max_web_calls_per_claim"],
                memory_hits=state.get("memory_hits", []),
                fake_model=state["run_options"]["fake_model"],
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="evidence",
                agent_id="evidence",
                route_reason="evidence planner failed; stop bounded retrieval",
                input_refs=[claim.id],
                status="error",
                message=type(error).__name__,
            )
            return {
                "evidence_finished_claim_ids": [*finished, claim.id],
                "warnings": [*state.get("warnings", []), f"evidence:{type(error).__name__}"],
            }
        if action.action == "web_search" and state.get("web_calls", {}).get(claim.id, 0) >= state[
            "run_options"
        ]["max_web_calls_per_claim"]:
            action = action.model_copy(
                update={
                    "action": "finish",
                    "action_reason": "已达到该主张的联网检索上限，转入现有证据审查。",
                }
            )
        if action.action == "rag_search" and state.get("search_steps", {}).get(claim.id, 0) >= state[
            "run_options"
        ]["max_search_steps_per_claim"]:
            action = action.model_copy(
                update={
                    "action": "finish",
                    "action_reason": "已达到该主张的检索步数上限，转入现有证据审查。",
                }
            )
        if not rag_searched and action.action != "rag_search":
            action = action.model_copy(
                update={
                    "action": "rag_search",
                    "action_reason": "当前 claim 尚无本地证据，按本地语料优先策略先执行 RAG。",
                }
            )
        deps.logger.emit(
            "route",
            node="evidence",
            agent_id="evidence",
            route_reason=action.action_reason,
            input_refs=[claim.id],
            memory_ids=action.memory_ids,
        )
        evidence_actions = [*state.get("evidence_actions", []), action]
        if action.action == "finish":
            return {
                "evidence_finished_claim_ids": [*finished, claim.id],
                "evidence_actions": evidence_actions,
                "forced_evidence_claim_ids": [claim_id for claim_id in forced if claim_id != claim.id],
            }
        if action.action == "rag_search":
            tool_result = deps.rag_tool.search(
                action.query,
                top_k=state["run_options"]["rag_top_k"],
                allowed_source_ids=(
                    set(state["run_options"]["allowed_source_ids"])
                    if state["run_options"].get("allowed_source_ids") is not None
                    else None
                ),
            )
            if state["run_options"].get("allowed_source_ids") is None and any(
                word in claim.text for word in ("今天", "刚刚", "最新", "目前")
            ):
                tool_result = tool_result.model_copy(update={"items": []})
            method = "rag"
        else:
            tool_result = deps.web_tool.search(
                action.query,
                mode=state["run_options"]["search_mode"],
                cache_key=state["run_options"].get("case_key"),
            )
            method = "web_search"
        _emit_tool_events(deps, node="evidence", claim_id=claim.id, result=tool_result)
        sources = dict(state.get("sources", {}))
        evidence = list(state.get("evidence_pool", []))
        if action.action == "web_search":
            for item in tool_result.items:
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    item,
                    tool_call_id=tool_result.tool_call_id,
                    extraction_method="web_search",
                )
                sources[source.id] = source
                _append_registered(evidence, registered)
            extracted_entries: list[dict[str, str]] = []
            extract_candidates = sorted(
                tool_result.items,
                key=lambda item: (not bool(item.raw_content), -item.relevance),
            )[: deps.settings.max_extracts_per_search]
            for item in extract_candidates:
                cached_content = (
                    deps.live_snapshot_store.read(item.source) if tool_result.cache_hit else None
                )
                if cached_content:
                    extracted = item.model_copy(
                        update={"quote": cached_content, "raw_content": None, "directness": 0.8}
                    )
                    extraction_call_id = tool_result.tool_call_id
                elif item.raw_content and len(item.raw_content.strip()) >= 200:
                    extracted = item.model_copy(
                        update={
                            "quote": item.raw_content,
                            "raw_content": None,
                            "directness": 0.8,
                        }
                    )
                    extraction_call_id = tool_result.tool_call_id
                else:
                    extract_result = deps.text_extract_tool.extract(item.source)
                    _emit_tool_events(
                        deps,
                        node="evidence",
                        claim_id=item.source.id,
                        result=extract_result,
                    )
                    if extract_result.status != "ok" or not extract_result.items:
                        continue
                    extracted = extract_result.items[0]
                    extraction_call_id = extract_result.tool_call_id
                snapshot_source = (
                    extracted.source
                    if cached_content
                    else deps.live_snapshot_store.persist(extracted.source, extracted.quote)
                )
                extracted = extracted.model_copy(update={"source": snapshot_source})
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    extracted,
                    tool_call_id=extraction_call_id,
                    extraction_method="text_extract",
                )
                sources[source.id] = source
                _append_registered(evidence, registered)
                extracted_entries.append(
                    {
                        "title": source.title,
                        "url": source.locator,
                        "snippet": extracted.quote[:500],
                        "source_type": source.source_type,
                        "publisher": source.publisher or "",
                        "published_at": source.published_at or "",
                        "provider": source.provider or "tavily",
                        "raw_content": "",
                        "snapshot_path": source.snapshot_path or "",
                        "content_hash": source.content_hash or "",
                        "stance": "neutral",
                    }
                )
            if state["run_options"]["search_mode"] == "auto" and extracted_entries:
                deps.web_tool.store_cache(action.query, extracted_entries)
        else:
            rag_items = tool_result.items
            if (
                action.action == "rag_search"
                and state["run_options"].get("allowed_source_ids") is None
                and any(word in claim.text for word in ("今天", "刚刚", "最新", "目前"))
            ):
                query_tokens = set(tokenize(claim.text))
                rag_items = [
                    item
                    for item in rag_items
                    if len(query_tokens & set(tokenize(item.quote))) >= 2
                ]
            for item in rag_items:
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    item,
                    tool_call_id=tool_result.tool_call_id,
                    extraction_method=method,
                )
                sources[source.id] = source
                _append_registered(evidence, registered)
        steps = dict(state.get("search_steps", {}))
        steps[claim.id] = steps.get(claim.id, 0) + 1
        web_calls = dict(state.get("web_calls", {}))
        if action.action == "web_search":
            web_calls[claim.id] = web_calls.get(claim.id, 0) + 1
        update: dict[str, Any] = {
            "sources": sources,
            "evidence_pool": evidence,
            "evidence_actions": evidence_actions,
            "search_steps": steps,
            "web_calls": web_calls,
        }
        if tool_result.status == "error":
            update["tool_errors"] = [
                *state.get("tool_errors", []),
                f"{tool_result.tool_name}:{tool_result.error_code}",
            ]
        if steps[claim.id] >= state["run_options"]["max_search_steps_per_claim"]:
            update["evidence_finished_claim_ids"] = [*finished, claim.id]
        return update

    return evidence_node
