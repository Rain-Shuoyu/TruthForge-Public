"""Streamlit rendering for an auditable TruthForge run."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
from main import run  # noqa: E402
from truthforge.services.config import load_demo_cases  # noqa: E402


def render_app(
    *,
    runner: Callable[..., dict[str, Any]] = run,
    cases_loader: Callable[[], dict[str, dict[str, Any]]] = load_demo_cases,
) -> None:
    st.set_page_config(page_title="TruthForge", page_icon="TF", layout="wide")
    st.title("TruthForge")
    st.caption("多智能体互联网事件考证与谣言粉碎系统")

    cases = cases_loader()
    case_key = st.selectbox("选择 Demo 案例", options=["自定义", *cases])
    default_query = "" if case_key == "自定义" else str(cases[case_key]["query"])
    query = st.text_area("输入待核查传闻", value=default_query, height=100)
    search_mode = st.selectbox("搜索模式", ["cache", "live", "auto", "off"], index=0)
    fake_model = st.checkbox("离线确定性模型", value=True)

    if st.button("开始核查", type="primary", disabled=not query.strip()):
        with st.status("多智能体正在核查…", expanded=True) as status:
            st.write("初始化知识库、短期状态与长期案例记忆")
            result = runner(
                query,
                case_key=None if case_key == "自定义" else case_key,
                search_mode=search_mode,
                fake_model=fake_model,
            )
            status.update(label="核查完成", state="complete", expanded=False)
        verdict = result["final_verdict"]
        left, right = st.columns(2)
        left.metric("总体结论", verdict["label"])
        right.metric("置信度", f"{verdict['confidence']:.2f}")
        st.subheader("Agent 流程")
        st.code(
            "Claim → Memory → Evidence(ReAct) → Credibility → Timeline → Contradiction → Verdict → Red Team → Reflection → Explanation"
        )
        st.subheader("主张拆解")
        st.dataframe(result["claims"], use_container_width=True)
        st.subheader("证据与来源")
        st.dataframe(result["evidence_pool"], use_container_width=True)
        st.subheader("红队反馈")
        st.dataframe(result.get("red_team_issues", []), use_container_width=True)
        st.subheader("详细报告")
        st.markdown(result["full_report"])
        st.download_button(
            "下载 Markdown 报告", result["full_report"], file_name="truthforge-report.md"
        )
        st.download_button(
            "下载结构化 JSON", str(result), file_name="truthforge-result.json", mime="application/json"
        )


def main() -> None:
    render_app()


if __name__ == "__main__":
    main()
