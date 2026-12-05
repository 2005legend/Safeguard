"""Live web research: web_search tool + planner routing (drift-lock)."""

from __future__ import annotations

import asyncio

import pytest

from src.core.llm import PLLM
from src.core.models import PersonaProfile
from src.core.tool_executor import ToolCallRequest, ToolExecutor

REW_SEARCH_HTML = """
<html><body><table>
<tr><td>1.&nbsp;</td><td>
<a rel="nofollow" class="result-link" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.tum.de%2Frobotics&amp;rut=abc">
 TUM Robotics Graduate Programs</a>
</td></tr><tr><td class="result-snippet">Technical University of Munich offers a leading M.Sc. robotics program.</td></tr>
<tr><td>2.&nbsp;</td><td>
<a rel="nofollow" class="result-link" href="https://www.rwth-aachen.de/robotics">RWTH Aachen Robotics</a>
</td></tr><tr><td class="result-snippet">RWTH's robotics institute ranks among the best in Germany.</td></tr>
</table></body></html>
"""


@pytest.fixture()
def persona() -> PersonaProfile:
    return PersonaProfile()


def test_planner_routes_research_question_to_web_search(persona):
    pl = PLLM()
    plan = asyncio.run(
        pl.plan(
            "suggest me top 5 universities in Germany for robotics",
            persona=persona,
            context={},
            memory={},
            tool_schemas=[],
        )
    )
    assert plan.tool_calls, "research question must produce a tool call"
    call = plan.tool_calls[0]
    assert call.tool_name == "web_search"
    assert "robotics" in str(call.arguments.get("query", ""))


def test_planner_leaves_memory_recall_alone(persona):
    pl = PLLM()
    plan = asyncio.run(
        pl.plan(
            "when is my thesis submission due?",
            persona=persona,
            context={},
            memory={},
            tool_schemas=[],
        )
    )
    assert not any(tc.tool_name == "web_search" for tc in plan.tool_calls)


def test_web_search_parsed_output(monkeypatch):
    ex = ToolExecutor()

    async def fake_fetch(url: str) -> str:
        assert "lite.duckduckgo.com" in url
        return REW_SEARCH_HTML

    monkeypatch.setattr(ex, "_search_fetch", fake_fetch)
    res = asyncio.run(
        ex.execute(
            ToolCallRequest(
                tool_name="web_search",
                arguments={
                    "query": "top robotics universities germany",
                    "max_results": 5,
                },
            )
        )
    )
    text = res.content
    assert "Top 2 results from the web" in text
    assert "TUM Robotics Graduate Programs" in text
    assert "rwth-aachen.de" in text
    assert "uddg" not in text, "redirect hops must be resolved to real URLs"


def test_web_search_graceful_when_no_results(monkeypatch):
    ex = ToolExecutor()

    async def fake_fetch(url: str) -> str:
        return "<html><body>nothing useful here</body></html>"

    monkeypatch.setattr(ex, "_search_fetch", fake_fetch)
    res = asyncio.run(
        ex.execute(
            ToolCallRequest(
                tool_name="web_search", arguments={"query": "obscure xyz"}
            )
        )
    )
    assert "couldn't extract clean results" in res.content


def test_web_search_is_registered_readonly():
    ex = ToolExecutor()
    spec = ex.get_tool("web_search")
    assert spec is not None
    assert spec.tier == 2
    assert spec.reversibility == "read_only"
