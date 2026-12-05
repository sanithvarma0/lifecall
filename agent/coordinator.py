"""The ADK coordinator agent (build/LLD.md section 6): Gemini plans the search and writes the
summary; the tools (agent/tools.py) do the work and hold the guards.

    LlmAgent "lifecall_coordinator" on LLM_MODEL_ORCHESTRATOR (Gemini 3.8 Flash on Vertex AI)
    Runner + InMemorySessionService, one session per request
    before/after tool callbacks emit `agent.step` events, so the console shows the agent working

The instruction states requirements; the agent chooses the order of tools and writes every
sentence of the summary itself.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from google.adk.agents import LlmAgent
from google.adk.models import Gemini
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from agent.summary_check import checked_summary
from agent.tools import RUNS, TOOLS, Run
from backend.settings import Settings, get_settings

APP_NAME = "lifecall"

INSTRUCTION = """You coordinate LifeCall's search for blood for one confirmed request. Phone calls to blood
centres are made by your tools, never by you.

Requirements:
- Find the centres near the request, fetch the portal's stock hints, rank the centres, then place one
  batch of calls to the best-ranked centres, then wait for the results. Place at most one batch.
- Pass place_calls_batch the facility ids in ranked order; the tool decides how many it calls.
- Never state a fact that is not among the confirmed facts returned by wait_for_results. If something was
  not confirmed, say "not confirmed". Never repeat the portal's stock figures as an answer.
- Always say which answers came from the builder answering in test mode and which from simulated blood
  banks; never present a simulated answer as a real centre's.
- Never give medical advice and never suggest another blood group or component.
- Finish with a ranked summary of at most three lines, best first: the centre, what it confirmed (units,
  hold, documents, conditions), and who answered. If nothing was confirmed, say so in one line."""


def build_agent(settings: Settings, on_event: Callable[[str, dict[str, Any]], None]) -> LlmAgent:
    model_name = settings.models.orchestrator
    model = Gemini(model=model_name, client_kwargs={
        "vertexai": True, "project": settings.models.project,
        "location": settings.models.location_for(model_name)})
    level = (settings.raw.get("orchestrator") or {}).get("thinking_level", "LOW")

    def before_tool(tool: Any, args: dict[str, Any], tool_context: Any) -> None:
        on_event("agent.step", {"tool": tool.name, "status": "started", "args": _short(args)})
        return None

    def after_tool(tool: Any, args: dict[str, Any], tool_context: Any, result: dict[str, Any]) -> None:
        on_event("agent.step", {"tool": tool.name, "status": "done", "result": _short(result)})
        return None

    return LlmAgent(
        name="lifecall_coordinator", model=model, instruction=INSTRUCTION, tools=list(TOOLS),
        generate_content_config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(thinking_level=level)),
        before_tool_callback=before_tool, after_tool_callback=after_tool)


def _short(value: Any, limit: int = 300) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "..."


async def run_request(run: Run, request_text: str, settings: Settings | None = None) -> str:
    """Hand one confirmed request to the agent and return its final summary."""
    settings = settings or get_settings()
    RUNS[run.request_id] = run
    agent = build_agent(settings, run.on_event)
    sessions = InMemorySessionService()
    runner = Runner(app_name=APP_NAME, agent=agent, session_service=sessions)
    session = await sessions.create_session(app_name=APP_NAME, user_id="coordinator",
                                            session_id=run.request_id)
    message = types.Content(role="user", parts=[types.Part(text=request_text)])
    summary = ""
    async for event in runner.run_async(user_id="coordinator", session_id=session.id, new_message=message):
        if event.is_final_response() and event.content and event.content.parts:
            summary = "".join(p.text or "" for p in event.content.parts if not getattr(p, "thought", False))
    outcomes = _outcomes(run)
    shown, problems = checked_summary(summary, outcomes, run.need)
    run.on_event("agent.summary", {"text": shown, "written_by": "agent" if not problems else "code",
                                   "agent_text": summary if problems else None, "problems": problems})
    return shown


def _outcomes(run: Run) -> list[dict[str, Any]]:
    """The calls' verified outcomes in the form wait_for_results gave the agent."""
    rows = []
    for call in run.calls:
        verified = call.get("outcome") or {}
        rows.append({"name": call["facility_name"], "status": call["status"], "outcome": call.get("verified_outcome"),
                     "answered_by": "builder (test mode)" if call["mode"] == "real" else "simulated blood bank",
                     "confirmed_facts": [{"name": f["name"], "value": f["value"], "quote": f["quote"]}
                                         for f in verified.get("facts", []) if f.get("confirmed")]})
    return rows
