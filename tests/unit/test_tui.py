import asyncio
from collections.abc import Callable
from typing import Any

from textual.color import Color
from textual.widgets import Button, Input, LoadingIndicator, Select, Static, Switch
from textual.widgets._select import SelectCurrent

from tui import CUSTOM_CASE, TruthForgeApp

DEMO_CASES = {
    "battery_overnight": {
        "title": "手机整夜充电",
        "query": "网传手机整夜充电一定会爆炸，是真的吗？",
        "search_mode": "cache",
    }
}


def fake_result() -> dict[str, Any]:
    return {
        "run_id": "run-test-001",
        "status": "completed",
        "claims": [{"id": "C1", "text": "自定义主张"}],
        "final_verdict": {
            "label": "误导性表述",
            "confidence": 0.82,
            "reasoning_summary": "绝对化表述缺少条件。",
            "claim_results": [
                {
                    "claim_id": "C1",
                    "label": "误导性表述",
                    "confidence": 0.82,
                    "rationale": "证据不支持绝对化结论。",
                    "missing_evidence": ["实际事故统计"],
                }
            ],
        },
        "citation_guard_passed": True,
        "revision_count": 1,
        "key_conclusions": [{"text": "需要结合设备和使用条件判断。"}],
        "sources": {
            "S1": {
                "id": "S1",
                "title": "官方安全说明",
                "publisher": "测试机构",
                "locator": "https://example.test/source",
                "snapshot_status": "stored",
            }
        },
        "evidence_pool": [
            {
                "id": "E1",
                "claim_id": "C1",
                "source_id": "S1",
                "quote": "来源正文。",
                "stance": "against",
                "relevance": 0.9,
                "directness": 0.8,
                "extraction_method": "rag",
                "status": "valid",
            }
        ],
        "credibility_assessments": [{"reason": "官方来源"}],
        "timeline_conflicts": [],
        "contradictions": [],
        "red_team_issues": [],
        "memory_hits": [],
        "warnings": [],
        "tool_errors": [],
        "full_report": "# TruthForge 考证报告\n\n## 结论\n\n误导性表述",
    }


async def wait_for(predicate: Callable[[], bool], pilot) -> None:
    for _ in range(100):
        if predicate():
            return
        await pilot.pause(0.01)
    raise AssertionError("condition did not become true")


def test_selecting_demo_fills_query_and_search_mode():
    async def scenario():
        app = TruthForgeApp(runner=lambda *_args, **_kwargs: fake_result(), demo_cases=DEMO_CASES)
        async with app.run_test(size=(120, 60)) as pilot:
            app.query_one("#case", Select).value = "battery_overnight"
            await pilot.pause()

            assert app.query_one("#claim", Input).value == DEMO_CASES["battery_overnight"]["query"]
            assert app.query_one("#search-mode", Select).value == "cache"

    asyncio.run(scenario())


def test_compact_layout_reserves_space_for_results_and_shows_branding():
    async def scenario():
        app = TruthForgeApp(runner=lambda *_args, **_kwargs: fake_result(), demo_cases=DEMO_CASES)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            logo = app.query_one("#logo", Static)
            controls = app.query_one("#controls")
            results = app.query_one("#results")
            assert "TRUTHFORGE" in str(logo.render())
            assert controls.region.height <= 9
            assert results.region.height > controls.region.height * 2

    asyncio.run(scenario())


def test_blank_custom_claim_does_not_start_verification():
    async def scenario():
        calls: list[dict[str, Any]] = []
        app = TruthForgeApp(
            runner=lambda *_args, **kwargs: calls.append(kwargs) or fake_result(),
            demo_cases=DEMO_CASES,
        )
        async with app.run_test(size=(120, 60)) as pilot:
            app.query_one("#case", Select).value = CUSTOM_CASE
            app.action_submit_run()
            await pilot.pause()

            assert calls == []
            assert "请输入待核查的主张" in str(app.query_one("#status", Static).render())
            assert app.query_one("#run", Button).disabled is False

    asyncio.run(scenario())


def test_control_row_stays_single_line_in_80_columns():
    async def scenario():
        app = TruthForgeApp(runner=lambda *_args, **_kwargs: fake_result(), demo_cases=DEMO_CASES)
        async with app.run_test(size=(80, 24)):
            control_row = app.query_one("#control-row")
            controls = [
                app.query_one(selector)
                for selector in ("#case", "#search-mode", "#profile", "#fake-model-control", "#actions")
            ]
            assert all(control.region.y == control_row.region.y for control in controls)
            assert all(control.region.bottom <= control_row.region.bottom for control in controls)
            assert all(control.region.right <= control_row.region.right for control in controls)
            assert [control.region.x for control in controls] == [2, 16, 30, 44, 57]
            assert all(
                app.query_one(selector, SelectCurrent).content_size.height == 1
                for selector in ("#case > SelectCurrent", "#search-mode > SelectCurrent", "#profile > SelectCurrent")
            )
            assert app.query_one("#fake-model-label", Static).region.height == 1
            assert app.query_one("#fake-model-label", Static).region.width == 4
            assert app.query_one("#fake-model", Switch).region == (48, 4, 6, 3)
            assert app.query_one("#run", Button).region == (57, 4, 8, 3)
            assert app.query_one("#reset", Button).region == (67, 4, 8, 3)

    asyncio.run(scenario())


def test_secondary_controls_share_the_surface_background():
    async def scenario():
        app = TruthForgeApp(runner=lambda *_args, **_kwargs: fake_result(), demo_cases=DEMO_CASES)
        async with app.run_test(size=(80, 24)):
            surface = Color(30, 30, 30)
            assert app.query_one("#fake-model-control").styles.background.a == 0
            assert app.query_one("#fake-model", Switch).styles.background == surface
            assert app.query_one("#reset", Button).styles.background == surface
            assert app.query_one("#run", Button).styles.background != surface

    asyncio.run(scenario())


def test_offline_model_control_targets_toggle_once_and_change_slider_color():
    async def scenario():
        app = TruthForgeApp(runner=lambda *_args, **_kwargs: fake_result(), demo_cases=DEMO_CASES)
        async with app.run_test(size=(120, 40)) as pilot:
            switch = app.query_one("#fake-model", Switch)
            on_color = switch.get_component_rich_style("switch--slider").color
            assert switch.value is True
            assert "-on" in switch.classes

            await pilot.click("#fake-model-label")
            await pilot.pause(0.4)
            off_color = switch.get_component_rich_style("switch--slider").color
            assert switch.value is False
            assert "-on" not in switch.classes
            assert off_color != on_color

            await pilot.click("#fake-model-control", offset=(0, 2))
            await pilot.pause(0.4)
            assert switch.value is True
            assert "-on" in switch.classes
            assert switch.get_component_rich_style("switch--slider").color == on_color

            await pilot.click("#fake-model")
            await pilot.pause(0.4)
            assert switch.value is False
            assert "-on" not in switch.classes
            assert switch.get_component_rich_style("switch--slider").color == off_color

    asyncio.run(scenario())


def test_offline_model_switch_supports_keyboard_toggle():
    async def scenario():
        app = TruthForgeApp(runner=lambda *_args, **_kwargs: fake_result(), demo_cases=DEMO_CASES)
        async with app.run_test(size=(120, 40)) as pilot:
            switch = app.query_one("#fake-model", Switch)
            app.set_focus(switch)
            await pilot.press("space")
            await pilot.pause()

            assert switch.value is False
            assert "-on" not in switch.classes

    asyncio.run(scenario())


def test_verification_uses_offline_slider_value():
    async def scenario():
        calls: list[tuple[str, dict[str, Any]]] = []

        def runner(query: str, **kwargs: Any) -> dict[str, Any]:
            calls.append((query, kwargs))
            return fake_result()

        app = TruthForgeApp(runner=runner, demo_cases=DEMO_CASES)
        async with app.run_test(size=(120, 60)) as pilot:
            app.query_one("#claim", Input).value = "自定义主张"
            app.query_one("#search-mode", Select).value = "off"
            app.query_one("#profile", Select).value = "no_memory"
            app.query_one("#fake-model", Switch).value = False
            await pilot.pause()
            app.action_submit_run()
            assert app.query_one("#run", Button).disabled is True
            assert app.query_one("#loading", LoadingIndicator).styles.display == "block"

            await wait_for(lambda: app.current_result is not None, pilot)

            assert calls == [
                (
                    "自定义主张",
                    {
                        "case_key": None,
                        "search_mode": "off",
                        "fake_model": False,
                        "profile": "no_memory",
                    },
                )
            ]
            assert "总体结论：误导性表述" in str(
                app.query_one("#verdict-summary", Static).render()
            )
            assert app.query_one("#claim-results").row_count == 1
            assert app.query_one("#evidence").row_count == 1
            assert app.query_one("#run", Button).disabled is False
            assert app.query_one("#loading", LoadingIndicator).styles.display == "none"
            assert "核查完成" in str(app.query_one("#status", Static).render())

    asyncio.run(scenario())


def test_run_button_click_starts_verification():
    async def scenario():
        calls: list[tuple[str, dict[str, Any]]] = []

        def runner(query: str, **kwargs: Any) -> dict[str, Any]:
            calls.append((query, kwargs))
            return fake_result()

        app = TruthForgeApp(runner=runner, demo_cases=DEMO_CASES)
        async with app.run_test(size=(120, 40)) as pilot:
            app.query_one("#claim", Input).value = "按钮点击主张"
            await pilot.click("#run")
            await wait_for(lambda: bool(calls), pilot)

            assert calls[0][0] == "按钮点击主张"

    asyncio.run(scenario())


def test_runner_error_restores_controls_and_sets_failure_status():
    async def scenario():
        def runner(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("model unavailable")

        app = TruthForgeApp(runner=runner, demo_cases=DEMO_CASES)
        async with app.run_test(size=(120, 60)) as pilot:
            app.current_result = fake_result()
            app.query_one("#claim", Input).value = "自定义主张"
            app.action_submit_run()

            assert app.current_result is None
            await wait_for(
                lambda: "核查失败" in str(app.query_one("#status", Static).render()), pilot
            )

            assert app.current_result is None
            assert app.query_one("#run", Button).disabled is False
            assert app.query_one("#loading", LoadingIndicator).styles.display == "none"
            assert "RuntimeError: model unavailable" in str(app.query_one("#status", Static).render())

    asyncio.run(scenario())
