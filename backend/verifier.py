"""The post-call verifier (build/LLD.md, section 9).

Two steps:
  1. Gemini reads the numbered transcript and proposes the outcome and the facts, each
     with the other side's exact words and the line they are on (structured output).
  2. Code decides what is confirmed. The model's view never confirms anything: a fact is
     confirmed only if its line is the other side's, its quote is in that line, and its
     value agrees with the quote (numbers, times, yes/no). An outcome stands only if the
     fact it needs (`outcome_needs` in voice/kinds.yaml) is confirmed; otherwise it
     becomes `unclear`.

Nothing here names a fact or a language: fact checks come from each fact's `check` in
voice/kinds.yaml, and the words for numbers and "no" from backend/lang/*.yaml.

    uv run python -m backend.verifier data/calls/<call_id>.json
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from backend.llm import Gemini
from backend.models import CallOutcome, FactSpec, Language, Outcome, VerifiedFact, outcome_meanings
from backend.settings import Settings, get_settings
from backend.text_match import negated, numbers_in, quote_in_line
from voice.engine.kinds import Kind, get_kind

INSTRUCTIONS = """You check a phone call that an AI assistant made to a blood bank or hospital.
You get the call's purpose, the facts it had to find out, what each possible outcome means, and the
numbered transcript. Lines marked "agent" are the assistant; lines marked "other" are the blood bank.

Report what the OTHER side actually said:
- outcome: the one outcome that fits what they said, by the meanings given.
- facts: each fact they stated. For each, give:
  - value: "yes" or "no" for yes/no facts; digits for numbers (for example "2"); for times, the
    time as they gave it (for example "4 pm", "16:00" or "2 hours"); otherwise a short plain value in English (the quote keeps their own words).
  - quote: their exact words that state it, copied from one "other" line, in the script written
    there. Never quote or paraphrase the agent's lines.
  - line_no: the number of that line.
- Leave a fact out if they did not state it. Never infer a fact from the agent's question or
  from silence. A question from them ("O negative?") is not an answer.
- language: the language the other side mostly spoke (te, hi or en).
The facts the assistant recorded during the call are listed too; they may be wrong."""

YES = {"yes", "y", "true"}
NO = {"no", "n", "false"}
PLACEHOLDER = re.compile(r"^<no\b")  # "<no content>", "<no speech>": not words anyone said
_HOUR = re.compile(r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", re.IGNORECASE)


# --- transcript ------------------------------------------------------------------

def transcript_lines(log: dict[str, Any]) -> list[dict[str, Any]]:
    """The spoken lines of a call log, renumbered from 1, without placeholders."""
    spoken = [line for line in log.get("lines", []) if not PLACEHOLDER.match(line.get("text", "").strip())]
    return [{"line_no": i, "speaker": line["speaker"], "text": line["text"].strip()}
            for i, line in enumerate(spoken, start=1)]


def numbered(lines: list[dict[str, Any]]) -> str:
    return "\n".join(f"[{line['line_no']}] {line['speaker']}: {line['text']}" for line in lines)


# --- code checks (LLD 9.2) -----------------------------------------------------------

def hours(value: str) -> set[int]:
    """The hour a time value names, in 12- and 24-hour form: "4 pm" and "16:00" -> {4, 16}."""
    match = _HOUR.search(value)
    if match:
        hour = int(match.group(1))
        if (match.group(3) or "").lower().startswith("p") and hour < 12:
            hour += 12
    else:
        found = numbers_in(value)
        if not found:
            return set()
        hour = min(found)
    return {hour, hour % 12, hour % 12 + 12} if hour <= 24 else set()


def check_value(spec: FactSpec, value: str, quote: str) -> str:
    """Why the value does not agree with the quote; empty if it does."""
    if spec.check == "yes_no":
        answer = value.strip().lower()
        if answer in NO:
            return "" if negated(quote) else "recorded as no, but their words do not say no"
        if answer in YES:
            return "recorded as yes, but their words say no" if negated(quote) else ""
        return "value must be yes or no"
    if spec.check == "number":
        wanted = numbers_in(value)
        if not wanted:
            return "value is not a number"
        return "" if wanted & numbers_in(quote) else "the number is not in their words"
    if spec.check == "time":
        wanted = hours(value)
        if not wanted:
            return "value is not a time"
        return "" if wanted & numbers_in(quote) else "the time is not in their words"
    return ""


def check_fact(spec: FactSpec, value: str, quote: str, line_no: int, lines: list[dict[str, Any]]) -> str:
    """Why a proposed fact is not confirmed; empty if it is."""
    if not 1 <= line_no <= len(lines):
        return f"there is no line {line_no}"
    line = lines[line_no - 1]
    if line["speaker"] != "other":
        return f"line {line_no} is the agent's, not theirs"
    if not quote.strip() or not quote_in_line(quote, line["text"]):
        return f"the quote is not in line {line_no}"
    return check_value(spec, value, quote)


def ground(kind: Kind, proposed: dict[str, Any], lines: list[dict[str, Any]],
           call_id: str, call_language: Language) -> CallOutcome:
    """Apply the code checks to the model's proposal (pure; no model call)."""
    specs = {f.name: f for f in kind.facts}
    facts: list[VerifiedFact] = []
    for raw in proposed.get("facts", []):
        spec = specs.get(str(raw.get("name", "")))
        if spec is None:
            continue
        value, quote = str(raw.get("value", "")).strip(), str(raw.get("quote", "")).strip()
        line_no = int(raw.get("line_no") or 0)
        reason = check_fact(spec, value, quote, line_no, lines)
        facts.append(VerifiedFact(name=spec.name, value=value, quote=quote, line_no=line_no,
                                  confirmed=not reason, reason=reason))
    # One entry per fact: a confirmed one wins over an unconfirmed one.
    best: dict[str, VerifiedFact] = {}
    for fact in facts:
        if fact.name not in best or (fact.confirmed and not best[fact.name].confirmed):
            best[fact.name] = fact
    facts = [best[name] for name in specs if name in best]

    allowed = outcome_meanings(kind.name)
    try:
        model_outcome = Outcome(str(proposed.get("outcome", "")))
    except ValueError:
        model_outcome = Outcome.UNCLEAR
    outcome = model_outcome if model_outcome in allowed else Outcome.UNCLEAR
    if not any(line["speaker"] == "other" for line in lines):
        outcome = Outcome.NO_ANSWER  # nobody spoke: nothing else can be true
    need = kind.outcome_needs.get(outcome.value)
    if need is not None:
        backing = best.get(need.fact)
        wanted = YES if need.value == "yes" else NO
        if backing is None or not backing.confirmed or backing.value.strip().lower() not in wanted:
            outcome = Outcome.UNCLEAR

    try:
        language = Language(str(proposed.get("language", "")))
    except ValueError:
        language = call_language
    return CallOutcome(call_id=call_id, kind=kind.name, outcome=outcome, model_outcome=model_outcome,
                       facts=facts, language=language, summary_en=summary(outcome, facts))


def summary(outcome: Outcome, facts: list[VerifiedFact]) -> str:
    """One line for the console, from confirmed facts only."""
    text = outcome.value.replace("_", " ").capitalize()
    confirmed = [f"{f.name.replace('_', ' ')}: {f.value}" for f in facts if f.confirmed]
    if confirmed:
        text += ". " + ", ".join(confirmed)
    unconfirmed = [f.name.replace("_", " ") for f in facts if not f.confirmed]
    if unconfirmed:
        text += ". Not confirmed: " + ", ".join(unconfirmed)
    return text + "."


# --- model step (LLD 9.1) ----------------------------------------------------------

def schema(kind: Kind) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "outcome": {"type": "string", "enum": [o.value for o in outcome_meanings(kind.name)]},
            "facts": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": [f.name for f in kind.facts]},
                    "value": {"type": "string"},
                    "quote": {"type": "string"},
                    "line_no": {"type": "integer"},
                },
                "required": ["name", "value", "quote", "line_no"],
            }},
            "language": {"type": "string", "enum": [lang.value for lang in Language]},
        },
        "required": ["outcome", "facts", "language"],
    }


def request_text(kind: Kind, log: dict[str, Any], lines: list[dict[str, Any]]) -> str:
    meta = log.get("meta", {})
    need = meta.get("need", {})
    facts = "\n".join(f"- {f.name} ({f.check.replace('_', '/')}): {f.description}" for f in kind.facts)
    meanings = "\n".join(f"- {o.value}: {text}" for o, text in outcome_meanings(kind.name).items())
    live = (log.get("result") or {}).get("facts") or []
    live_text = "\n".join(f"- {f['name']} = {f['value']} (quoted as: {f['said_as']})" for f in live) or "- none"
    need_text = ", ".join(f"{k}: {v}" for k, v in need.items()) or "not given"
    return (f"Purpose of the call: {kind.goal}\nWhat was needed: {need_text}\n\n"
            f"Facts to find:\n{facts}\n\nOutcomes:\n{meanings}\n\n"
            f"Facts the assistant recorded during the call:\n{live_text}\n\n"
            f"Transcript:\n{numbered(lines) or '(nobody spoke)'}")


def verify_call(log: dict[str, Any], gemini: Gemini | None = None, settings: Settings | None = None, *,
                model: str | None = None, thinking_level: str | None = None) -> CallOutcome:
    """Verify one call log (the worker's data/calls/<call_id>.json). The model and thinking come
    from config.yaml `verifier` unless given (evals/verifier_speed.py compares them)."""
    settings = settings or get_settings()
    meta = log.get("meta", {})
    kind = get_kind(meta.get("kind", "blood_bank_availability"))
    lines = transcript_lines(log)
    call_language = Language(meta.get("language", settings.voice.default_language))
    if not any(line["speaker"] == "other" for line in lines):
        proposed: dict[str, Any] = {"outcome": Outcome.NO_ANSWER.value, "facts": [], "language": call_language}
    else:
        gemini = gemini or Gemini(settings)
        cfg = settings.raw.get("verifier") or {}
        level = thinking_level or cfg.get("thinking_level", "MEDIUM")
        model = model or {"lite": settings.models.lite}.get(cfg.get("model", ""), settings.models.writer)
        proposed = gemini.json(model=model, system=INSTRUCTIONS,
                               user=request_text(kind, log, lines), schema=schema(kind), thinking_level=level)
    return ground(kind, proposed, lines, log.get("call_id", meta.get("call_id", "")), call_language)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    for path in sys.argv[1:]:
        log = json.loads(Path(path).read_text(encoding="utf-8"))
        result = verify_call(log)
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
