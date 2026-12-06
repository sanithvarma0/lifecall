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

from agent.summary_check import checked_summary, unconfirmed
from agent.tools import RUNS, TOOLS, Run, answered_by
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
- Always say who answered each call, as the tools report it (answered_by): the builder in test mode, the
  judge on their own phone, a real blood bank on a live enquiry call, or a simulated blood bank. Never
  present a simulated answer, or the builder's or judge's, as a real centre's.
- Never give medical advice and never suggest another blood group or component.
- Finish with a ranked summary of at most three lines, best first: the centre, what it confirmed (units in
  stock, documents, any conditions), and who answered. Name only the facts it confirmed; do not list the
  ones it did not give. For a centre that confirmed it has none, say it has none in stock, not "0 units
  available". If nothing was confirmed, say so in one line.
- Never call request_hold or notify_requester on your own. Only when a message says the coordinator approved
  a hold at a centre: call request_hold for that centre (unless the message says to send the details without a
  hold), then call notify_requester for it if the hold was confirmed or no hold call was wanted. Then reply in
  at most two lines: whether they agreed to keep the units aside and until when, and whether the SMS was sent
  or only previewed. Never say blood is reserved or held unless request_hold returned hold_confirmed,
  and never say they refused unless it returned hold_refused or declined: any other outcome means there was no
  clear answer on the hold call."""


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
    run.runner = Runner(app_name=APP_NAME, agent=agent, session_service=sessions)
    session = await sessions.create_session(app_name=APP_NAME, user_id="coordinator",
                                            session_id=run.request_id)
    run.session_id = session.id
    summary = await _turn(run, request_text)
    outcomes = _outcomes(run)
    shown, problems = checked_summary(summary, outcomes, run.need)
    run.on_event("agent.summary", {"text": shown, "written_by": "agent" if not problems else "code",
                                   "agent_text": summary if problems else None, "problems": problems})
    return shown


async def _turn(run: Run, text: str) -> str:
    """Send the agent one message in its session and return its final reply."""
    message = types.Content(role="user", parts=[types.Part(text=text)])
    reply = ""
    async for event in run.runner.run_async(user_id="coordinator", session_id=run.session_id, new_message=message):
        if event.is_final_response() and event.content and event.content.parts:
            reply = "".join(p.text or "" for p in event.content.parts if not getattr(p, "thought", False))
    return reply


def approval_message(run: Run) -> str:
    """The message that resumes the agent after the coordinator approves a hold (LLD section 6)."""
    approval = run.hold_approval or {}
    if approval.get("send_without_hold"):
        return (f"The coordinator approved centre {approval['facility_id']} and chose to send the details "
                "without a hold call.")
    return f"The coordinator approved a hold at {approval['facility_id']}."


async def resume_for_hold(run: Run) -> str:
    """Resume the request's agent session once a hold is approved. The agent's reply is checked like the
    summary; if it states a number no call confirmed, the console shows a line written by code instead."""
    reply = await _turn(run, approval_message(run))
    problems = unconfirmed(reply, _outcomes(run), run.need) if reply.strip() else ["the agent wrote no reply"]
    shown = hold_line(run) if problems else reply
    run.on_event("hold.status", {"status": "summary", "text": shown, "written_by": "code" if problems else "agent",
                                 "agent_text": reply if problems else None, "problems": problems})
    return shown


def hold_line(run: Run) -> str:
    """What happened with the hold, from the verified hold call alone."""
    call = run.hold_call
    if call is None:
        return "No hold call was made."
    if call.get("verified_outcome") != "hold_confirmed":
        return f"{call['facility_name']} did not confirm a hold ({call.get('verified_outcome') or call['status']})."
    facts = {f["name"]: f["value"] for f in (call.get("outcome") or {}).get("facts", []) if f.get("confirmed")}
    until = f" ({facts['hold_until']})" if facts.get("hold_until") else ""
    return f"{call['facility_name']} confirmed the hold{until}."


def _outcomes(run: Run) -> list[dict[str, Any]]:
    """The calls' verified outcomes in the form wait_for_results gave the agent."""
    rows = []
    for call in run.calls:
        verified = call.get("outcome") or {}
        rows.append({"name": call["facility_name"], "status": call["status"], "outcome": call.get("verified_outcome"),
                     "answered_by": answered_by(call),
                     "confirmed_facts": [{"name": f["name"], "value": f["value"], "quote": f["quote"]}
                                         for f in verified.get("facts", []) if f.get("confirmed")]})
    return rows
