"""Retrieval and evidence-registration graph nodes."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.graph.nodes.fallbacks import fallback_verdict
from truthforge.models.domain import (
    EvidenceAdmission,
    KeyConclusion,
    RetrievalCandidate,
    Source,
    ToolItem,
)
from truthforge.models.state import TruthForgeState
from truthforge.tools.vector import tokenize, topic_match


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


def _append_registered(evidence, registered) -> bool:
    if registered.id in {entry.id for entry in evidence}:
        return False
    evidence.append(registered)
    return True


def _new_claim_evidence(evidence, claim_id: str, existing_evidence_ids: set[str]):
    return [
        item
        for item in evidence
        if item.claim_id == claim_id and item.id not in existing_evidence_ids
    ]


def _normalized_query(query: str) -> str:
    return " ".join(query.casefold().split())


def _retarget_forced_query(claim, action, prior_web_queries: list[str], red_team_issues):
    existing_queries = {_normalized_query(query) for query in prior_web_queries if query.strip()}
    if _normalized_query(action.query) not in existing_queries:
        return action
    terms = [
        *[
            issue.description
            for issue in red_team_issues
            if issue.claim_id == claim.id and issue.recommended_route == "evidence"
        ],
        *claim.required_evidence,
        *claim.conditions,
        "独立原始研究",
        "权威指南",
    ]
    for term in terms:
        candidate = f"{claim.text} {term}".strip()
        if term and _normalized_query(candidate) not in existing_queries:
            return action.model_copy(
                update={
                    "query": candidate,
                    "action_reason": "红队补证查询与既有联网查询重复，改为检索未覆盖的必要证据或条件。",
                }
            )
    suffix = 1
    while True:
        candidate = f"{claim.text} 补证检索 {suffix}"
        if _normalized_query(candidate) not in existing_queries:
            return action.model_copy(
                update={
                    "query": candidate,
                    "action_reason": "红队补证查询与既有联网查询重复，改为使用新的有界补证查询。",
                }
            )
        suffix += 1


def _canonical_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _verified_requirement_supports(
    deps: GraphDependencies,
    state: TruthForgeState,
    claim,
    item: ToolItem,
    admission: EvidenceAdmission,
) -> EvidenceAdmission:
    valid_requirement_ids = {requirement.id for requirement in claim.requirements}
    verified = []
    seen_ids: set[str] = set()
    quote = _canonical_text(item.quote)
    for support in admission.requirement_supports:
        if support.requirement_id in seen_ids or support.requirement_id not in valid_requirement_ids:
            continue
        if _canonical_text(support.anchor) not in quote:
            continue
        try:
            verification = deps.requirement_support_agent.verify(
                claim,
                item,
                support,
                fake_model=state["run_options"]["fake_model"],
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="evidence",
                agent_id="requirement_support",
                route_reason="requirement support verification failed; coverage rejected",
                input_refs=[claim.id, item.source.id, support.requirement_id],
                status="error",
                message=type(error).__name__,
            )
            continue
        if (
            verification.claim_id != claim.id
            or verification.source_id != item.source.id
            or verification.content_hash != item.content_hash
            or verification.requirement_id != support.requirement_id
            or verification.anchor != support.anchor
            or not verification.supported
        ):
            continue
        seen_ids.add(support.requirement_id)
        verified.append(support)
    return admission.model_copy(
        update={
            "requirement_supports": verified,
            "covered_requirement_ids": [support.requirement_id for support in verified],
        }
    )


def _assess_item(
    deps: GraphDependencies,
    state: TruthForgeState,
    claim,
    item: ToolItem,
    *,
    stage: str,
    candidate_admission: EvidenceAdmission | None = None,
    node: str = "evidence",
) -> tuple[ToolItem | None, EvidenceAdmission | None, str | None]:
    del state, candidate_admission
    topical = topic_match(claim.text, f"{item.source.title}\n{item.quote}")
    admission = EvidenceAdmission(
        claim_id=claim.id,
        source_id=item.source.id,
        content_hash=item.content_hash,
        stage=stage,
        decision="direct_evidence" if topical.admitted else "irrelevant",
        stance=item.stance,
        relevance=max(item.relevance, topical.directness) if topical.admitted else item.relevance,
        directness=max(item.directness, topical.directness) if topical.admitted else item.directness,
        covered_claim_elements=["当前主张的核心主题"] if topical.admitted else [],
        missing_claim_elements=[] if topical.admitted else ["当前主张的核心主题"],
        reason=topical.reason,
    )
    deps.logger.emit(
        "route",
        node=node,
        agent_id="evidence",
        route_reason=f"deterministic topical admission: {admission.decision}",
        input_refs=[claim.id, item.source.id],
        status="ok",
        message=admission.reason,
    )
    if not topical.admitted:
        return None, admission, "semantic_irrelevant"
    return (
        item.model_copy(
            update={
                "relevance": admission.relevance,
                "directness": admission.directness,
                "semantic_admission": admission,
            }
        ),
        admission,
        None,
    )


def _append_candidate(
    candidates: list[RetrievalCandidate], claim_id: str, item: ToolItem, *, stage: str
) -> None:
    candidate = RetrievalCandidate(
        claim_id=claim_id,
        source_id=item.source.id,
        stage=stage,
        title=item.source.title,
        locator=item.source.locator,
        publisher=item.source.publisher,
        quote=item.quote,
        content_hash=item.content_hash,
        raw_content_hash=(
            f"sha256:{hashlib.sha256(item.raw_content.encode('utf-8')).hexdigest()}"
            if item.raw_content
            else None
        ),
        retrieval_reason=item.retrieval_reason,
    )
    if candidate not in candidates:
        candidates.append(candidate)


def _is_admission_failure(error_code: str | None) -> bool:
    return error_code is not None and (
        error_code.startswith("semantic_admission_error:")
        or error_code == "semantic_admission_binding_mismatch"
    )


def _append_admission(
    admissions: list[EvidenceAdmission], admission: EvidenceAdmission | None
) -> None:
    if admission is not None:
        admissions.append(admission)


def _complete_evidence_pass(
    state: TruthForgeState,
    finished: set[str],
    forced: set[str],
    claim_id: str,
    *,
    evidence_actions=None,
    forced_outcome: str | None = None,
    warning: str | None = None,
) -> dict[str, Any]:
    update: dict[str, Any] = {
        "evidence_finished_claim_ids": [*sorted(finished), *([] if claim_id in finished else [claim_id])],
        "forced_evidence_claim_ids": [item for item in forced if item != claim_id],
    }
    if evidence_actions is not None:
        update["evidence_actions"] = evidence_actions
    if claim_id in forced and forced_outcome:
        outcomes = dict(state.get("forced_evidence_outcomes", {}))
        outcomes[claim_id] = forced_outcome
        update["forced_evidence_outcomes"] = outcomes
    if warning:
        update["warnings"] = [*state.get("warnings", []), warning]
    return update


def _admission_decisions(
    admissions: list[EvidenceAdmission], errors: list[str]
) -> dict[str, int]:
    decisions = {
        "direct_evidence": 0,
        "background_only": 0,
        "irrelevant": 0,
        "agent_error": sum(error.startswith("semantic_admission_error:") for error in errors),
        "binding_error": sum(
            error == "semantic_admission_binding_mismatch" for error in errors
        ),
    }
    for admission in admissions:
        decisions[admission.decision] += 1
    return decisions


def _classify_empty_attempt(
    tool_result,
    semantic_decisions: dict[str, int],
    admission_errors: list[str],
    duplicate_evidence_ids: list[str],
) -> str | None:
    if tool_result.status != "ok" or tool_result.error_code:
        return tool_result.error_code
    if duplicate_evidence_ids:
        return "duplicate_evidence_only"
    if admission_errors:
        return "admission_error"
    if semantic_decisions["background_only"] or semantic_decisions["irrelevant"]:
        return "no_semantic_match"
    return "no_usable_evidence"


def _record_retrieval_outcome(
    state: TruthForgeState,
    claim_id: str,
    *,
    action: str,
    status: str,
    error_code: str | None,
    forced: bool,
    admitted_evidence_ids: list[str],
    usable_evidence_ids: list[str],
    duplicate_evidence_ids: list[str] | None = None,
    semantic_decisions: dict[str, int] | None = None,
) -> dict[str, dict[str, object]]:
    outcomes = dict(state.get("retrieval_outcomes", {}))
    current = dict(outcomes.get(claim_id, {}))
    attempts = list(current.get("attempts", []))
    attempt = {
        "action": action,
        "status": status,
        "error_code": error_code,
        "forced": forced,
        "no_topical_match": error_code == "no_topical_match",
        "no_semantic_match": error_code == "no_semantic_match",
        "duplicate_evidence_only": error_code == "duplicate_evidence_only",
        "admission_error": error_code == "admission_error",
        "no_usable_evidence": error_code == "no_usable_evidence",
        "admitted_evidence_ids": admitted_evidence_ids,
        "usable_evidence_ids": usable_evidence_ids,
        "duplicate_evidence_ids": duplicate_evidence_ids or [],
        "semantic_decisions": semantic_decisions
        or {
            "direct_evidence": 0,
            "background_only": 0,
            "irrelevant": 0,
            "agent_error": 0,
            "binding_error": 0,
        },
    }
    attempts.append(attempt)
    outcomes[claim_id] = {"attempts": attempts, "last_attempt": attempt}
    return outcomes


def _forced_retrieval_outcome(tool_result, outcome_error_code: str | None, usable_evidence_ids: list[str]) -> str:
    if tool_result.status == "error":
        return "tool_error"
    if outcome_error_code:
        return outcome_error_code
    return "completed" if usable_evidence_ids else "no_usable_evidence"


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
        admissions: list[EvidenceAdmission] = []
        candidates: list[RetrievalCandidate] = []
        for item in rag_result.items:
            _append_candidate(candidates, claim.id, item, stage="rag_chunk")
            admitted_item, admission, _ = _assess_item(
                deps, state, claim, item, stage="rag_chunk", node="baseline"
            )
            _append_admission(admissions, admission)
            if admitted_item is None:
                continue
            source, registered = deps.evidence_registry.register(
                claim.id,
                admitted_item,
                tool_call_id=rag_result.tool_call_id,
                extraction_method="rag",
            )
            sources[source.id] = source
            evidence.append(registered)
        for item in web_result.items:
            _append_candidate(candidates, claim.id, item, stage="web_candidate")
            admitted_item, admission, _ = _assess_item(
                deps, state, claim, item, stage="web_candidate", node="baseline"
            )
            _append_admission(admissions, admission)
            if admitted_item is None and (admission is None or admission.decision != "background_only"):
                continue
            body_item = admitted_item or item
            cached_content = deps.live_snapshot_store.read(body_item.source) if web_result.cache_hit else None
            if cached_content:
                snapshot_source = deps.live_snapshot_store.hydrate(body_item.source, cached_content)
                extracted = body_item.model_copy(
                    update={"source": snapshot_source, "quote": cached_content, "raw_content": None}
                )
                extraction_call_id = web_result.tool_call_id
            elif body_item.raw_content and len(body_item.raw_content.strip()) >= 200:
                hydrated_source = deps.live_snapshot_store.hydrate(
                    body_item.source, body_item.raw_content
                )
                extracted = body_item.model_copy(
                    update={
                        "source": hydrated_source,
                        "quote": body_item.raw_content,
                        "raw_content": None,
                    }
                )
                extraction_call_id = web_result.tool_call_id
            else:
                extract_result = deps.text_extract_tool.extract(body_item.source)
                _emit_tool_events(
                    deps,
                    node="baseline",
                    claim_id=claim.id,
                    result=extract_result,
                )
                if extract_result.status != "ok" or not extract_result.items:
                    continue
                extracted = extract_result.items[0]
                extraction_call_id = extract_result.tool_call_id
            hydrated_source = deps.live_snapshot_store.hydrate(extracted.source, extracted.quote)
            extracted = extracted.model_copy(update={"source": hydrated_source})
            admitted_body, body_admission, _ = _assess_item(
                deps,
                state,
                claim,
                extracted,
                stage="web_body",
                candidate_admission=(
                    admission if admission is not None and admission.decision == "direct_evidence" else None
                ),
                node="baseline",
            )
            _append_admission(admissions, body_admission)
            if admitted_body is None:
                continue
            snapshot_source = (
                admitted_body.source
                if cached_content
                else deps.live_snapshot_store.persist(admitted_body.source, admitted_body.quote)
            )
            admitted_body = admitted_body.model_copy(update={"source": snapshot_source})
            source, registered = deps.evidence_registry.register(
                claim.id,
                admitted_body,
                tool_call_id=extraction_call_id,
                extraction_method="text_extract",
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
            "retrieval_candidates": candidates,
            "evidence_admissions": admissions,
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
        existing_evidence_ids = {item.id for item in existing}
        is_forced = claim.id in forced
        web_calls = state.get("web_calls", {}).get(claim.id, 0)
        forced_web_calls = state.get("forced_web_calls", {}).get(claim.id, 0)
        max_web_calls = state["run_options"]["max_web_calls_per_claim"]
        max_forced_web_calls = state["run_options"]["max_forced_web_calls_per_claim"]
        has_rag = any(item.extraction_method == "rag" for item in existing)
        rag_searched = state.get("search_steps", {}).get(claim.id, 0) > 0
        has_web = any(
            item.extraction_method == "text_extract" and item.status == "valid" for item in existing
        )
        rag_evidence_sufficient = not is_forced and any(
            item.extraction_method == "rag"
            and item.status == "valid"
            and item.relevance >= 0.5
            and item.directness >= 0.65
            for item in existing
        )
        if is_forced and forced_web_calls >= max_forced_web_calls:
            warning = "red_team_forced_retrieval_blocked_by_budget"
            deps.logger.emit(
                "route",
                node="evidence",
                route_reason="red-team forced retrieval budget exhausted",
                input_refs=[claim.id],
                status="ok",
            )
            retrieval_outcomes = _record_retrieval_outcome(
                state,
                claim.id,
                action="web_search",
                status="blocked",
                error_code="forced_web_budget_exhausted",
                forced=True,
                admitted_evidence_ids=[],
                usable_evidence_ids=[],
            )
            update = _complete_evidence_pass(
                state,
                finished,
                forced,
                claim.id,
                forced_outcome="blocked_by_budget",
                warning=warning,
            )
            update["retrieval_outcomes"] = retrieval_outcomes
            return update
        try:
            prior_web_queries = [
                item.query
                for item in state.get("evidence_actions", [])
                if item.claim_id == claim.id and item.action == "web_search"
            ]
            action = deps.evidence_agent.plan(
                claim,
                has_rag_evidence=has_rag,
                rag_searched=rag_searched,
                has_web_evidence=has_web,
                rag_evidence_sufficient=rag_evidence_sufficient,
                web_calls=web_calls,
                max_web_calls=max_web_calls,
                forced_evidence_pass=is_forced,
                forced_web_calls=forced_web_calls,
                max_forced_web_calls=max_forced_web_calls,
                memory_hits=state.get("memory_hits", []),
                red_team_issues=state.get("red_team_issues", []),
                prior_web_queries=prior_web_queries,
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
            return _complete_evidence_pass(
                state,
                finished,
                forced,
                claim.id,
                forced_outcome="planner_error" if is_forced else None,
                warning=f"evidence:{type(error).__name__}",
            )
        if is_forced and action.action == "web_search":
            action = _retarget_forced_query(
                claim,
                action,
                prior_web_queries,
                state.get("red_team_issues", []),
            )
        if action.action == "web_search" and not is_forced and web_calls >= max_web_calls:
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
            return _complete_evidence_pass(
                state,
                finished,
                forced,
                claim.id,
                evidence_actions=evidence_actions,
                forced_outcome="no_action" if is_forced else None,
                warning="red_team_forced_retrieval_no_action" if is_forced else None,
            )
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
        candidates = list(state.get("retrieval_candidates", []))
        admissions = list(state.get("evidence_admissions", []))
        attempt_admissions: list[EvidenceAdmission] = []
        admission_errors: list[str] = []
        duplicate_evidence_ids: list[str] = []
        if action.action == "web_search":
            body_candidates: list[tuple[ToolItem, EvidenceAdmission | None]] = []
            for item in tool_result.items:
                _append_candidate(candidates, claim.id, item, stage="web_candidate")
                admitted_item, admission, error_code = _assess_item(
                    deps, state, claim, item, stage="web_candidate"
                )
                _append_admission(admissions, admission)
                _append_admission(attempt_admissions, admission)
                if _is_admission_failure(error_code):
                    admission_errors.append(error_code)
                if admission is not None and admission.decision == "background_only":
                    body_candidates.append((item, None))
                if admitted_item is not None:
                    body_candidates.append((admitted_item, admission))
            extracted_entries: list[dict[str, str]] = []
            extract_candidates = sorted(
                body_candidates,
                key=lambda entry: (not bool(entry[0].raw_content), -entry[0].relevance),
            )[: deps.settings.max_extracts_per_search]
            for item, candidate_admission in extract_candidates:
                cached_content = (
                    deps.live_snapshot_store.read(item.source) if tool_result.cache_hit else None
                )
                if cached_content:
                    snapshot_source = deps.live_snapshot_store.hydrate(item.source, cached_content)
                    extracted = item.model_copy(
                        update={
                            "source": snapshot_source,
                            "quote": cached_content,
                            "raw_content": None,
                            "directness": 0.8,
                        }
                    )
                    extraction_call_id = tool_result.tool_call_id
                elif item.raw_content and len(item.raw_content.strip()) >= 200:
                    hydrated_source = deps.live_snapshot_store.hydrate(item.source, item.raw_content)
                    extracted = item.model_copy(
                        update={
                            "source": hydrated_source,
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
                        claim_id=claim.id,
                        result=extract_result,
                    )
                    if extract_result.status != "ok" or not extract_result.items:
                        continue
                    extracted = extract_result.items[0]
                    extraction_call_id = extract_result.tool_call_id
                hydrated_source = deps.live_snapshot_store.hydrate(extracted.source, extracted.quote)
                extracted = extracted.model_copy(update={"source": hydrated_source})
                admitted_item, admission, error_code = _assess_item(
                    deps,
                    state,
                    claim,
                    extracted,
                    stage="web_body",
                    candidate_admission=candidate_admission,
                )
                _append_admission(admissions, admission)
                _append_admission(attempt_admissions, admission)
                if _is_admission_failure(error_code):
                    admission_errors.append(error_code)
                if admitted_item is None:
                    continue
                snapshot_source = (
                    admitted_item.source
                    if cached_content
                    else deps.live_snapshot_store.persist(admitted_item.source, admitted_item.quote)
                )
                admitted_item = admitted_item.model_copy(update={"source": snapshot_source})
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    admitted_item,
                    tool_call_id=extraction_call_id,
                    extraction_method="text_extract",
                )
                sources[source.id] = source
                if not _append_registered(evidence, registered):
                    duplicate_evidence_ids.append(registered.id)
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
                _append_candidate(candidates, claim.id, item, stage="rag_chunk")
                admitted_item, admission, error_code = _assess_item(
                    deps, state, claim, item, stage="rag_chunk"
                )
                _append_admission(admissions, admission)
                _append_admission(attempt_admissions, admission)
                if _is_admission_failure(error_code):
                    admission_errors.append(error_code)
                if admitted_item is None:
                    continue
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    admitted_item,
                    tool_call_id=tool_result.tool_call_id,
                    extraction_method=method,
                )
                sources[source.id] = source
                if not _append_registered(evidence, registered):
                    duplicate_evidence_ids.append(registered.id)
        steps = dict(state.get("search_steps", {}))
        steps[claim.id] = steps.get(claim.id, 0) + 1
        updated_web_calls = dict(state.get("web_calls", {}))
        updated_forced_web_calls = dict(state.get("forced_web_calls", {}))
        if action.action == "web_search":
            if is_forced:
                updated_forced_web_calls[claim.id] = forced_web_calls + 1
            else:
                updated_web_calls[claim.id] = web_calls + 1
        new_evidence = _new_claim_evidence(evidence, claim.id, existing_evidence_ids)
        admitted_evidence_ids = [item.id for item in new_evidence]
        usable_evidence_ids = [
            item.id
            for item in new_evidence
            if item.status == "valid" and item.extraction_method in {"rag", "text_extract"}
        ]
        semantic_decisions = _admission_decisions(attempt_admissions, admission_errors)
        outcome_error_code = tool_result.error_code
        if tool_result.status == "ok" and not admitted_evidence_ids:
            outcome_error_code = _classify_empty_attempt(
                tool_result,
                semantic_decisions,
                admission_errors,
                duplicate_evidence_ids,
            )
        retrieval_outcomes = _record_retrieval_outcome(
            state,
            claim.id,
            action=action.action,
            status=tool_result.status,
            error_code=outcome_error_code,
            forced=is_forced,
            admitted_evidence_ids=admitted_evidence_ids,
            usable_evidence_ids=usable_evidence_ids,
            duplicate_evidence_ids=duplicate_evidence_ids,
            semantic_decisions=semantic_decisions,
        )
        update: dict[str, Any] = {
            "sources": sources,
            "evidence_pool": evidence,
            "retrieval_candidates": candidates,
            "evidence_admissions": admissions,
            "evidence_actions": evidence_actions,
            "search_steps": steps,
            "web_calls": updated_web_calls,
            "forced_web_calls": updated_forced_web_calls,
            "retrieval_outcomes": retrieval_outcomes,
        }
        if admission_errors:
            update["warnings"] = [
                *state.get("warnings", []),
                *sorted(set(admission_errors)),
            ]
        if is_forced and action.action == "web_search":
            outcomes = dict(state.get("forced_evidence_outcomes", {}))
            outcomes[claim.id] = _forced_retrieval_outcome(
                tool_result, outcome_error_code, usable_evidence_ids
            )
            update["forced_evidence_outcomes"] = outcomes
        if tool_result.status == "error":
            update["tool_errors"] = [
                *state.get("tool_errors", []),
                f"{tool_result.tool_name}:{tool_result.error_code}",
            ]
        if is_forced and action.action == "web_search":
            update.update(
                _complete_evidence_pass(
                    state,
                    finished,
                    forced,
                    claim.id,
                )
            )
        elif steps[claim.id] >= state["run_options"]["max_search_steps_per_claim"]:
            update.update(
                _complete_evidence_pass(
                    state,
                    finished,
                    forced,
                    claim.id,
                )
            )
        return update

    return evidence_node
