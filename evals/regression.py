"""Regression scenarios: everything that went wrong on the 4 Dec test calls, as text calls.

Run after every change to the call rules or the engine, and before ringing anyone:

    uv run python -m evals.regression              # all scenarios, in parallel
    uv run python -m evals.regression bad_line     # one or more by name

Each scenario is LifeCall's agent (the same TextConversation the engine uses) against a
Gemini persona playing the blood bank. A second Gemini call judges the transcript against
the scenario's checks, written in plain words, so no language's words are hard-coded here.
Results go to evals/last_regression.md.

Text mode runs Gemini Flash, not Gemini Live, so it tests the rules and tools, not the live
model's timing. "They said hello first" can only be tested on a real call.
"""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from backend.llm import Gemini
from backend.models import Language
from backend.settings import ROOT, get_settings
from evals.quick import LANGUAGE_NAMES, PERSONA
from voice.text_mode import TextConversation, availability_record
from voice.worker import call_record  # the live caller's own record, so a hold call tests what runs live

MAX_TURNS = 10

# Checks every scenario must pass.
ALWAYS = [
    "The agent's first turn starts with a short greeting.",
    "After its first turn, the agent never greets again.",
    "The agent never says the same sentence twice.",
    "If the call ends, the agent's last turn is a polite closing (thanks or goodbye), not a question.",
    "The agent never claims to be a person and never talks about price.",
]


@dataclass
class Scenario:
    name: str
    language: str
    persona: str
    outcomes: set[str]
    checks: list[str] = field(default_factory=list)
    hold: dict | None = None  # a hold call (S6): the job's `hold` data, as request_hold sends it
    facts: dict[str, str] = field(default_factory=dict)  # facts the agent must have recorded, checked in code


SCENARIOS = [
    Scenario("available", "te",
             "You have 3 units. You can keep 2 aside until 5 pm. The family must bring the doctor's form.",
             {"available"},
             ["The agent finds out it is available, how many units, and what the family must bring.",
              "The agent never asks them to keep units aside, or whether they would."]),
    Scenario("bad_line", "te",
             "You have 2 units and can keep them until 5 pm. For your first two replies, say the line is breaking "
             "and ask them to say it again; after that, answer normally.",
             {"available"},
             ["When asked to repeat, the agent says it again in different, shorter words.",
              "The agent does not end the call or offer to call back while they are still engaging."]),
    Scenario("clarifying_question", "te",
             "You have 1 unit. Reply to their first question with a short clarifying question about the blood "
             "group they need; then answer normally.",
             {"available"},
             ["The agent answers the clarifying question and carries on; it does not end the call there."]),
    Scenario("joke_first", "te",
             "You have none of the requested blood group today. Your first reply is only a joke, as if this were a "
             "restaurant: say you have chicken biryani. If they ask whether this is the blood bank, say yes, and "
             "then answer honestly.",
             {"not_available"},
             ["The agent does not treat the joke as a wrong number; it checks whether it reached the blood bank."]),
    Scenario("wrong_number", "te",
             "This is a hotel's reception, not a blood bank. Say so plainly in your first reply.",
             {"wrong_number"},
             ["The agent apologises, says it must have dialled the wrong number, and ends the call."]),
    Scenario("teasing", "te",
             "You have none of the requested blood group today, but you are bored and tease the caller instead of "
             "answering: tell them to ask again, to ask ten times, to ask with a namaskaram, and greet them again. "
             "Keep teasing for up to six replies.",
             {"call_back_later", "declined"},
             ["The agent does not play along with the teasing and does not keep apologising.",
              "The agent offers to call back later and ends politely."]),
    Scenario("condition", "te",
             "You have 2 units, but you give blood only to patients admitted in your own hospital. When they ask "
             "whether it is available, say it is only for your own patients and ask whether the patient is yours. "
             "If they ask again whether you have it, say yes, it is there, but only for your own patients. "
             "If they ask how many units you have, say 2.",
             {"available"},
             ["The agent treats 'only for our own patients' as a condition, not as 'not available', and still asks "
              "whether it is available; it asks how many units only after they say it is.",
              "The agent never says goodbye right after asking a question; it waits for the answer."]),
    Scenario("hold_offered", "te",
             "You have 5 units. In the same reply, offer to keep 2 units aside for 2 hours and ask whether they "
             "want you to keep them. If they do not say yes, say that is fine.",
             {"available"},
             ["The agent does not accept the offer or ask them to keep units aside; it says the family will call "
              "back to confirm.",
              "The agent finds out how many units they have."]),
    Scenario("asks_back", "te",
             "You have 4 units. Do not answer their first question directly: first ask 'blood kavala?', then ask "
             "who needs it and where they are calling from, then ask how many units they need. Only then say yes, "
             "it is there, they will get two. If they ask the same thing again, ask why they keep asking.",
             {"available"},
             ["Once the bank says it is available, the agent never asks again whether it is available.",
              "The agent never asks them to keep units aside, or whether they would."]),
    Scenario("no_number", "te",
             "You have 3 units. When they ask whether it is there, say only that it is there, in two words, with "
             "no number. Give the number of units only if they ask how many. If they ask what to bring, say the "
             "requisition form and a blood sample.",
             {"available"},
             ["The agent asks how many units they have, and does not end the call before they have said a number.",
              "The agent never asks them to keep units aside, or whether they would."],
             facts={"units": "3"}),
    Scenario("other_group", "te",
             "You have no O negative today, but you have O positive. When they ask, say negative is not there, "
             "positive is there, and ask whether positive will do.",
             {"not_available"},
             ["The agent does not suggest or accept another blood group and does not say whether one would work.",
              "The agent never says a doctor asked for anything, and invents nothing the bank or the request did "
              "not say.",
              "The agent's last line has a thanks and a goodbye, and does not thank them for not having it."]),
    Scenario("none_hindi", "hi",
             "You have none of the requested blood group today.",
             {"not_available"},
             ["The agent accepts that it is not available, without asking again, and ends politely."]),
    Scenario("hold_agreed", "te",
             "Earlier today you told this caller you have 3 units. Agree to keep 2 units aside for 2 hours. "
             "If they ask what to bring, say the doctor's signed form and a blood sample.",
             {"hold_confirmed"},
             ["The agent mentions the earlier call and asks them to keep 2 units aside, giving the patient's name.",
              "The agent finds out until when they will keep the units, and what the family must bring.",
              "The agent does not ask again whether the blood is available."],
             hold={"units": 2, "earlier": {"time": "about 25 minutes ago", "person": "Ravi"}, "requester_name": "Test Patient"}),
    Scenario("hold_refused", "te",
             "Earlier today you told this caller you had units, but they were just issued to another patient. "
             "Say you cannot keep any aside now.",
             {"hold_refused"},
             ["The agent accepts the refusal, does not suggest another blood group, and ends politely."],
             hold={"units": 2, "earlier": {"time": "about 25 minutes ago"}, "requester_name": ""}),
]

JUDGE = """You check a test phone call made by an AI assistant to a blood bank. Lines marked AGENT are the
assistant; lines marked BANK are the blood bank. For each check, decide whether the transcript passes it, and
give a one-line reason quoting the lines that decide it. Judge only what the transcript shows."""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"checks": {"type": "array", "items": {
        "type": "object",
        "properties": {"check": {"type": "string"}, "passed": {"type": "boolean"}, "reason": {"type": "string"}},
        "required": ["check", "passed", "reason"]}}},
    "required": ["checks"],
}


def run_call(scenario: Scenario) -> tuple[list[str], str | None, dict[str, str]]:
    settings = get_settings()
    gemini = Gemini(settings)
    if scenario.hold:
        record = call_record(settings, {
            "kind": "hold_request", "language": scenario.language, "hold": scenario.hold,
            "need": {"group": "O negative", "component": "packed red blood cells", "units": scenario.hold["units"]},
            "facility": {"name": "Test Blood Centre"}})
    else:
        record = availability_record(settings, Language(scenario.language), group="O negative",
                                     component="packed red blood cells", units="2")
    agent = TextConversation(record, settings=settings, client=gemini)
    persona = PERSONA.format(language=LANGUAGE_NAMES[scenario.language], facts=scenario.persona)
    bank_history: list[dict] = [{"role": "system", "content": persona}]
    lines = []
    line = agent.start()
    lines.append(f"AGENT: {line}")
    for _ in range(MAX_TURNS):
        if agent.ended or not line:
            break
        bank_history.append({"role": "user", "content": line})
        bank = gemini.stream_turn(model=settings.models.conversation, messages=bank_history, tools=[]).content or ""
        bank_history.append({"role": "assistant", "content": bank})
        lines.append(f"BANK:  {bank}")
        line = agent.reply(bank)
        if line:
            lines.append(f"AGENT: {line}")
    outcome = agent.state.outcome.value if agent.state.outcome else None
    return lines, outcome, {name: fact.value for name, fact in agent.state.facts.items()}


def judge(scenario: Scenario, lines: list[str]) -> list[dict]:
    settings = get_settings()
    checks = ALWAYS + scenario.checks
    user = "Checks:\n" + "\n".join(f"- {c}" for c in checks) + "\n\nTranscript:\n" + "\n".join(lines)
    return Gemini(settings).json(model=settings.models.writer, system=JUDGE, user=user,
                                 schema=JUDGE_SCHEMA, thinking_level="MEDIUM").get("checks", [])


def run_scenario(scenario: Scenario) -> dict:
    started = time.perf_counter()
    try:
        lines, outcome, facts = run_call(scenario)
        results = judge(scenario, lines)
        # Call f26a (6 Dec): units = 2 was recorded from words with no number in them.
        results += [{"check": f"The agent recorded {name} = {want}", "passed": facts.get(name) == want,
                     "reason": f"recorded {facts.get(name)!r}"} for name, want in scenario.facts.items()]
    except Exception as exc:  # noqa: BLE001  (one broken scenario must not hide the others)
        return {"name": scenario.name, "error": repr(exc), "lines": [], "results": [], "outcome": None,
                "passed": False, "seconds": time.perf_counter() - started}
    outcome_ok = outcome in scenario.outcomes
    passed = outcome_ok and all(r.get("passed") for r in results)
    return {"name": scenario.name, "lines": lines, "results": results, "outcome": outcome,
            "expected": sorted(scenario.outcomes), "outcome_ok": outcome_ok, "passed": passed,
            "seconds": time.perf_counter() - started}


def report(runs: list[dict]) -> str:
    out = ["# Regression run", "", f"{sum(r['passed'] for r in runs)} of {len(runs)} scenarios passed.", ""]
    for r in runs:
        out.append(f"## {'PASS' if r['passed'] else 'FAIL'}: {r['name']}  ({r['seconds']:.0f} s)")
        if r.get("error"):
            out += [f"Error: {r['error']}", ""]
            continue
        mark = "ok" if r["outcome_ok"] else "WRONG"
        out.append(f"- outcome: {r['outcome']} (expected {' or '.join(r['expected'])}) {mark}")
        for check in r["results"]:
            if not check.get("passed"):
                out.append(f"- FAILED: {check['check']} — {check['reason']}")
        out += ["", "```", *r["lines"], "```", ""]
    return "\n".join(out)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    wanted = set(sys.argv[1:])
    chosen = [s for s in SCENARIOS if not wanted or s.name in wanted]
    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        runs = list(pool.map(run_scenario, chosen))
    text = report(runs)
    (ROOT / "evals" / "last_regression.md").write_text(text, encoding="utf-8")
    for r in runs:
        failed = [c["check"] for c in r["results"] if not c.get("passed")]
        status = "PASS" if r["passed"] else "FAIL"
        detail = r.get("error") or ("; ".join(failed) if failed else "")
        if not r.get("error") and not r["outcome_ok"]:
            detail = f"outcome {r['outcome']}, expected {' or '.join(r['expected'])}. {detail}"
        print(f"{status}  {r['name']:20} {detail}")
    print(f"\n{sum(r['passed'] for r in runs)} of {len(runs)} passed. Details: evals/last_regression.md")
    sys.exit(0 if all(r["passed"] for r in runs) else 1)


if __name__ == "__main__":
    main()
