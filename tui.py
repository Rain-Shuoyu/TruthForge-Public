"""Textual terminal interface for TruthForge verification runs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from textual import events, on, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    LoadingIndicator,
    Markdown,
    Select,
    Static,
    Switch,
    TabbedContent,
    TabPane,
)

from main import run as default_runner
from truthforge.services.config import load_demo_cases

RunResult = dict[str, Any]
Runner = Callable[..., RunResult]

CUSTOM_CASE = "__custom__"
SEARCH_MODES = ("cache", "live", "auto", "off")
PROFILES = ("full", "no_reflection", "no_memory", "single_agent")


class TruthForgeApp(App[None]):
    """Run and inspect TruthForge verification jobs in a terminal."""

    TITLE = "TruthForge"
    SUB_TITLE = "多智能体事实核查"
    CSS = """
    Screen {
        layout: vertical;
    }

    #controls {
        height: 9;
        padding: 0 1;
        border: double $primary;
        background: $surface;
    }

    #brand-row {
        height: 2;
        align: left middle;
    }

    #logo {
        width: auto;
        color: $accent;
        text-style: bold;
    }

    #tagline {
        width: auto;
        margin-left: 2;
        color: $text-muted;
    }

    #status {
        width: 1fr;
        height: 1;
        content-align: right middle;
        color: $text-muted;
    }

    #control-row {
        height: 3;
        align: left middle;
    }

    #claim-row {
        height: 3;
        align: left middle;
    }

    #claim {
        width: 1fr;
    }

    #case, #search-mode, #profile {
        width: 12;
        min-width: 12;
        max-width: 12;
        height: 3;
        margin-right: 2;
    }

    #case > SelectCurrent,
    #search-mode > SelectCurrent,
    #profile > SelectCurrent {
        height: 3;
        padding: 0;
    }

    #case > SelectCurrent > #label,
    #search-mode > SelectCurrent > #label,
    #profile > SelectCurrent > #label {
        height: 1;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }

    #fake-model-control {
        width: 11;
        min-width: 11;
        max-width: 11;
        height: 3;
        margin-right: 2;
        align: left middle;
        background: transparent;
    }

    #fake-model-label {
        width: 4;
        height: 1;
        color: $text;
        text-style: bold;
        text-wrap: nowrap;
    }

    #fake-model {
        box-sizing: border-box;
        width: 6;
        min-width: 6;
        max-width: 6;
        height: 3;
        padding: 0;
        background: $surface;
    }

    #fake-model .switch--slider {
        color: $text-muted;
        background: $surface-darken-1;
    }

    #fake-model.-on .switch--slider {
        color: $accent;
        background: $surface-darken-1;
    }

    #actions {
        width: 18;
        min-width: 18;
        max-width: 18;
        height: 3;
    }

    #actions Button {
        width: 8;
        height: 3;
        min-width: 8;
        max-width: 8;
        margin-right: 2;
        text-wrap: nowrap;
    }

    #actions Button:last-child {
        margin-right: 0;
    }

    #run {
        background: $accent;
        color: $text;
    }

    #reset {
        background: $surface;
        color: $text;
        border-top: tall $surface;
        border-bottom: tall $surface-darken-1;
    }

    #reset:hover {
        background: $surface-darken-1;
        border-top: tall $surface-darken-1;
    }

    #loading {
        width: 1;
        height: 1;
        margin-left: 1;
        display: none;
    }

    #results {
        height: 1fr;
        min-height: 14;
        margin: 0 1 1 1;
        border: round $primary 30%;
    }

    TabPane {
        padding: 0 1;
    }

    .summary {
        height: auto;
        margin-bottom: 0;
    }

    .section-title {
        height: 1;
        margin-top: 0;
        text-style: bold;
        color: $accent;
    }

    DataTable {
        height: 1fr;
        min-height: 5;
    }

    #evidence-detail, #review-content {
        height: 12;
        border: round $secondary;
        padding: 0 1;
        margin-top: 0;
        overflow: auto;
    }

    #report {
        height: 1fr;
        overflow: auto;
    }
    """

    BINDINGS = [
        ("ctrl+enter", "submit_run", "开始核查"),
        ("ctrl+r", "reset_form", "重置"),
        ("ctrl+q", "quit", "退出"),
    ]

    def __init__(
        self,
        *,
        runner: Runner | None = None,
        demo_cases: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        super().__init__()
        self.runner = runner or default_runner
        self.demo_cases = dict(demo_cases if demo_cases is not None else load_demo_cases())
        self.current_result: RunResult | None = None
        self._evidence_by_id: dict[str, dict[str, Any]] = {}
        self._sources_by_id: dict[str, dict[str, Any]] = {}

    def compose(self) -> ComposeResult:
        case_options = [("自定义", CUSTOM_CASE)] + [
            (f"{case_id} · {case.get('title', case_id)}", case_id)
            for case_id, case in self.demo_cases.items()
        ]
        yield Header(show_clock=True)
        with Vertical(id="controls"):
            with Horizontal(id="brand-row"):
                yield Label("◈  TRUTHFORGE", id="logo")
                yield Label("VERIFY · TRACE · EXPLAIN", id="tagline")
                yield Static("就绪", id="status")
                yield LoadingIndicator(id="loading")
            with Horizontal(id="control-row"):
                yield Select(
                    case_options,
                    value=CUSTOM_CASE,
                    allow_blank=False,
                    id="case",
                )
                yield Select(
                    [(mode, mode) for mode in SEARCH_MODES],
                    value="cache",
                    allow_blank=False,
                    id="search-mode",
                )
                yield Select(
                    [(profile, profile) for profile in PROFILES],
                    value="full",
                    allow_blank=False,
                    id="profile",
                )
                with Horizontal(id="fake-model-control"):
                    yield Label("离线", id="fake-model-label")
                    yield Switch(value=True, id="fake-model", tooltip="离线确定性模型")
                with Horizontal(id="actions"):
                    yield Button("开始核查", variant="primary", id="run")
                    yield Button("重置", id="reset")
            with Horizontal(id="claim-row"):
                yield Input(placeholder="输入需要核查的传闻或事实主张…", id="claim")
        with TabbedContent(id="results"):
            with TabPane("结论", id="verdict-tab"):
                yield Static("尚未运行核查。", id="verdict-summary", classes="summary")
                yield Label("主张裁决", classes="section-title")
                yield DataTable(id="claim-results")
                yield Label("核心结论", classes="section-title")
                yield Static("—", id="conclusions")
            with TabPane("证据", id="evidence-tab"):
                yield DataTable(id="evidence")
                yield Static("选择一条证据以查看详情。", id="evidence-detail")
            with TabPane("审查", id="review-tab"):
                yield Static("尚未生成审查信息。", id="review-content")
            with TabPane("报告", id="report-tab"):
                yield Markdown("# TruthForge\n\n尚未生成报告。", id="report")
        yield Footer()

    def on_mount(self) -> None:
        claims = self.query_one("#claim-results", DataTable)
        claims.add_columns("主张", "结论", "置信度", "理由", "待补证据")
        evidence = self.query_one("#evidence", DataTable)
        evidence.add_columns(
            "证据 ID",
            "主张",
            "来源",
            "立场",
            "相关度",
            "直接性",
            "方式",
            "状态",
        )

    @on(Select.Changed, "#case")
    def on_case_changed(self, event: Select.Changed) -> None:
        case_id = event.value
        if case_id == Select.BLANK or case_id == CUSTOM_CASE:
            return
        case = self.demo_cases[str(case_id)]
        self.query_one("#claim", Input).value = str(case["query"])
        self.query_one("#search-mode", Select).value = str(case.get("search_mode", "cache"))

    @on(Button.Pressed, "#run")
    def on_run_pressed(self) -> None:
        self.action_submit_run()

    @on(Button.Pressed, "#reset")
    def on_reset_pressed(self) -> None:
        self.action_reset_form()

    def on_click(self, event: events.Click) -> None:
        if event.control.id in {"fake-model-label", "fake-model-control"}:
            event.stop()
            self.query_one("#fake-model", Switch).toggle()

    def action_submit_run(self) -> None:
        if self.is_verification_running:
            return
        query = self.query_one("#claim", Input).value.strip()
        if not query:
            self._set_status("请输入待核查的主张。")
            self.notify("请输入待核查的主张。", severity="warning", markup=False)
            return
        self.current_result = None
        self._evidence_by_id = {}
        self._sources_by_id = {}
        self._clear_results()
        self._set_controls_disabled(True)
        self._set_status("正在初始化知识库并运行核查…")
        self.run_verification(
            query,
            self._selected_case(),
            str(self.query_one("#search-mode", Select).value),
            self.query_one("#fake-model", Switch).value,
            str(self.query_one("#profile", Select).value),
        )

    def action_reset_form(self) -> None:
        if self.is_verification_running:
            return
        self.query_one("#case", Select).value = CUSTOM_CASE
        self.query_one("#claim", Input).value = ""
        self.query_one("#search-mode", Select).value = "cache"
        self.query_one("#profile", Select).value = "full"
        self.query_one("#fake-model", Switch).value = True
        self.current_result = None
        self._evidence_by_id = {}
        self._sources_by_id = {}
        self._clear_results()
        self._set_status("就绪：输入主张或选择一个 Demo 案例。")

    @property
    def is_verification_running(self) -> bool:
        return self.query_one("#run", Button).disabled

    @work(thread=True, exclusive=True)
    def run_verification(
        self,
        query: str,
        case_key: str | None,
        search_mode: str,
        fake_model: bool,
        profile: str,
    ) -> None:
        try:
            result = self.runner(
                query,
                case_key=case_key,
                search_mode=search_mode,
                fake_model=fake_model,
                profile=profile,
            )
        except Exception as error:
            self.call_from_thread(self._render_error, error)
            return
        self.call_from_thread(self._render_result, result)

    @on(DataTable.RowSelected, "#evidence")
    def on_evidence_selected(self, event: DataTable.RowSelected) -> None:
        evidence_id = str(event.row_key.value)
        evidence = self._evidence_by_id.get(evidence_id)
        if evidence is None:
            return
        source = self._sources_by_id.get(str(evidence.get("source_id")), {})
        detail = "\n".join(
            [
                f"来源：{source.get('title', evidence.get('source_id', '未知来源'))}",
                f"发布方：{source.get('publisher') or '未知'}",
                f"URL：{source.get('locator') or '—'}",
                f"快照：{source.get('snapshot_status') or '—'}",
                "",
                str(evidence.get("quote") or "无证据摘录。"),
            ]
        )
        self.query_one("#evidence-detail", Static).update(detail)

    def _selected_case(self) -> str | None:
        value = self.query_one("#case", Select).value
        return None if value in {Select.BLANK, CUSTOM_CASE} else str(value)

    def _set_controls_disabled(self, disabled: bool) -> None:
        self.query_one("#loading", LoadingIndicator).styles.display = "block" if disabled else "none"
        for selector, widget_type in (
            ("#case", Select),
            ("#claim", Input),
            ("#search-mode", Select),
            ("#profile", Select),
            ("#fake-model", Switch),
            ("#run", Button),
            ("#reset", Button),
        ):
            self.query_one(selector, widget_type).disabled = disabled

    def _set_status(self, message: str) -> None:
        self.query_one("#status", Static).update(message)

    def _render_result(self, result: RunResult) -> None:
        self.current_result = result
        self._evidence_by_id = {
            str(item["id"]): item for item in result.get("evidence_pool", []) if item.get("id")
        }
        self._sources_by_id = {
            str(source_id): source for source_id, source in result.get("sources", {}).items()
        }
        self._render_verdict(result)
        self._render_evidence(result)
        self._render_review(result)
        self.query_one("#report", Markdown).update(
            str(result.get("full_report") or "# TruthForge\n\n未生成报告。")
        )
        run_id = result.get("run_id", "—")
        self._set_status(f"核查完成：{result.get('status', 'completed')} · 运行 ID：{run_id}")
        self._set_controls_disabled(False)
        self.query_one("#results", TabbedContent).active = "verdict-tab"
        self.notify("核查完成。", severity="information", markup=False)

    def _render_error(self, error: Exception) -> None:
        self._set_controls_disabled(False)
        self._set_status(f"核查失败：{type(error).__name__}: {error}")
        self.notify(f"核查失败：{error}", severity="error", markup=False)

    def _render_verdict(self, result: RunResult) -> None:
        verdict = result.get("final_verdict") or {}
        label = verdict.get("label", "—")
        confidence = verdict.get("confidence")
        confidence_text = "—" if confidence is None else f"{float(confidence):.2f}"
        citation = "通过" if result.get("citation_guard_passed") else "未通过"
        self.query_one("#verdict-summary", Static).update(
            "\n".join(
                [
                    f"总体结论：{label}",
                    f"置信度：{confidence_text}",
                    f"引用校验：{citation}",
                    f"修订次数：{result.get('revision_count', 0)}",
                    str(verdict.get("reasoning_summary") or ""),
                ]
            )
        )
        table = self.query_one("#claim-results", DataTable)
        table.clear()
        claims = {str(item.get("id")): item for item in result.get("claims", [])}
        for item in verdict.get("claim_results", []):
            claim_id = str(item.get("claim_id", "—"))
            table.add_row(
                str(claims.get(claim_id, {}).get("text", claim_id)),
                str(item.get("label", "—")),
                f"{float(item.get('confidence', 0)):.2f}",
                str(item.get("rationale", "—")),
                "；".join(item.get("missing_evidence", [])) or "—",
                key=claim_id,
            )
        conclusions = result.get("key_conclusions", [])
        conclusion_text = "\n".join(
            f"• {item.get('text', '—')}" for item in conclusions
        ) or "—"
        self.query_one("#conclusions", Static).update(conclusion_text)

    def _render_evidence(self, result: RunResult) -> None:
        table = self.query_one("#evidence", DataTable)
        table.clear()
        for item in result.get("evidence_pool", []):
            evidence_id = str(item.get("id", "—"))
            source = self._sources_by_id.get(str(item.get("source_id")), {})
            table.add_row(
                evidence_id,
                str(item.get("claim_id", "—")),
                str(source.get("title") or item.get("source_id", "—")),
                str(item.get("stance", "—")),
                f"{float(item.get('relevance', 0)):.2f}",
                f"{float(item.get('directness', 0)):.2f}",
                str(item.get("extraction_method", "—")),
                str(item.get("status", "—")),
                key=evidence_id,
            )
        detail = "选择一条证据以查看详情。" if result.get("evidence_pool") else "没有收集到证据。"
        self.query_one("#evidence-detail", Static).update(detail)

    def _render_review(self, result: RunResult) -> None:
        sections = [
            self._format_items("可信度审查", result.get("credibility_assessments", [])),
            self._format_items("时间线冲突", result.get("timeline_conflicts", [])),
            self._format_items("逻辑矛盾", result.get("contradictions", [])),
            self._format_items("红队反馈", result.get("red_team_issues", [])),
            self._format_items("长期记忆命中", result.get("memory_hits", [])),
            self._format_strings("警告", result.get("warnings", [])),
            self._format_strings("工具错误", result.get("tool_errors", [])),
        ]
        self.query_one("#review-content", Static).update("\n\n".join(sections))

    @staticmethod
    def _format_items(title: str, items: list[dict[str, Any]]) -> str:
        if not items:
            return f"{title}：无"
        lines = []
        for item in items:
            description = (
                item.get("description")
                or item.get("summary")
                or item.get("reason")
                or item.get("title")
                or str(item)
            )
            lines.append(f"• {description}")
        return f"{title}：\n" + "\n".join(lines)

    @staticmethod
    def _format_strings(title: str, items: list[str]) -> str:
        return f"{title}：" + ("\n" + "\n".join(f"• {item}" for item in items) if items else "无")

    def _clear_results(self) -> None:
        self.query_one("#verdict-summary", Static).update("尚未运行核查。")
        self.query_one("#claim-results", DataTable).clear()
        self.query_one("#conclusions", Static).update("—")
        self.query_one("#evidence", DataTable).clear()
        self.query_one("#evidence-detail", Static).update("选择一条证据以查看详情。")
        self.query_one("#review-content", Static).update("尚未生成审查信息。")
        self.query_one("#report", Markdown).update("# TruthForge\n\n尚未生成报告。")


def main() -> None:
    TruthForgeApp().run()


if __name__ == "__main__":
    main()
