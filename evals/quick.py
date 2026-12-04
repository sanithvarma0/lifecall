"""A quick text call: LifeCall's agent against a Gemini playing a blood bank.

A first, small version of the evals (build/LLD.md, section 12). It uses the same
TextConversation the voice worker uses, so it tests what runs on a call.

    uv run python -m evals.quick --language te --behaviour as_portal
"""

from __future__ import annotations

import argparse
import sys
import time

from backend.llm import Gemini
from backend.models import Language
from backend.settings import get_settings
from voice.text_mode import TextConversation, availability_record

BEHAVIOURS = {
    "as_portal": "You have 3 units of the requested blood group and component. You can keep 2 aside for 2 hours. "
                 "The family must bring the doctor's requisition form and a blood sample for cross-matching.",
    "none_today": "You have none of the requested blood group and component today.",
    "one_unit_needs_form": "You have only 1 unit. You can keep it until 6 pm, only if the family brings the "
                           "doctor's signed requisition form.",
    "switch_to_hindi": "You have 2 units and can keep them until 4 pm. After your first reply, switch to Hindi "
                       "and stay in it.",
    # The builder's tease test on 4 Dec: a joke must not be taken as a wrong number.
    "jokes_first": "You have none of the requested blood group today. Your first reply is only a joke, as if this "
                   "were a restaurant: say you have chicken biryani. If they ask whether this is the blood bank, "
                   "say yes, it is, and then answer honestly.",
    # The builder's test on 4 Dec: teasing the caller to see whether it repeats itself mechanically.
    "annoyer": "You have none of the requested blood group today, but you are bored and tease the caller instead "
               "of answering: tell them to ask again, to repeat it, to ask ten times, to ask with a namaskaram, "
               "and greet them again. Keep teasing for up to six replies. If the caller stops repeating itself "
               "and says it will call back later, let it go.",
}

PERSONA = """You are the person answering the phone at a busy licensed blood bank in India. This is a role-play test.
Speak like real staff on the phone: short, informal, a little hurried, in {language}, mixing in English words as people do.
Answer only what you are asked; never volunteer your stock. Ask who is calling if they do not say.
Facts for this call: {facts}
Your name is Ravi. Reply with only what you say aloud, one or two short sentences."""

LANGUAGE_NAMES = {"te": "Telugu", "hi": "Hindi", "en": "English"}


def run(language: str, behaviour: str, max_turns: int = 10, model: str | None = None) -> None:
    settings = get_settings()
    gemini = Gemini(settings)
    record = availability_record(settings, Language(language), group="O negative",
                                 component="packed red blood cells", units="2")
    tool_log: list[str] = []
    agent = TextConversation(record, settings=settings, client=gemini, model=model,
                             on_tool=lambda n, a, r: tool_log.append(f"{n} {a} -> {r}"))
    print(f"agent model: {agent.model}", flush=True)
    persona = PERSONA.format(language=LANGUAGE_NAMES[language], facts=BEHAVIOURS[behaviour])
    bank_history: list[dict] = [{"role": "system", "content": persona}]

    started = time.perf_counter()
    line = agent.start()
    print(f"AGENT: {line}", flush=True)
    for _ in range(max_turns):
        if agent.ended or not line:
            break
        bank_history.append({"role": "user", "content": line})
        bank = gemini.stream_turn(model=settings.models.conversation, messages=bank_history, tools=[]).content or ""
        bank_history.append({"role": "assistant", "content": bank})
        print(f"BANK:  {bank}", flush=True)
        for entry in tool_log:
            print(f"       [{entry}]")
        tool_log.clear()
        t0 = time.perf_counter()
        line = agent.reply(bank)
        if line:
            print(f"AGENT: {line}  ({(time.perf_counter() - t0):.1f} s)", flush=True)
    for entry in tool_log:
        print(f"       [{entry}]")

    state = agent.state
    print("\n--- result")
    print(f"ended:   {state.end_reason}   total {time.perf_counter() - started:.0f} s")
    print(f"outcome: {state.outcome.value if state.outcome else 'not set'}")
    for fact in state.facts.values():
        print(f"fact:    {fact.name} = {fact.value}   (said: {fact.said_as})")
    if state.missing_required:
        print(f"missing: {', '.join(state.missing_required)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--language", default="te", choices=list(LANGUAGE_NAMES))
    parser.add_argument("--behaviour", default="as_portal", choices=list(BEHAVIOURS))
    parser.add_argument("--model", default=None, help="The agent's conversation model (default from settings)")
    args = parser.parse_args()
    run(args.language, args.behaviour, model=args.model)


if __name__ == "__main__":
    main()
