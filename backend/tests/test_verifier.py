"""Tests for the verifier's code checks, number words and negation. No network: the
model's proposal is written by hand, using lines from the 4 Dec test calls."""

from __future__ import annotations

import pytest
import yaml

from backend.models import Language, Outcome
from backend.text_match import LANG_DIR, negated, numbers_in
from backend.verifier import check_value, ground, hours, schema, summary, transcript_lines
from voice.engine.kinds import get_kind

AVAIL = get_kind("blood_bank_availability")
HOLD = get_kind("hold_request")


def lines_of(*pairs: tuple[str, str]) -> list[dict]:
    return transcript_lines({"lines": [{"speaker": s, "text": t} for s, t in pairs]})


def fact(name: str, value: str, quote: str, line_no: int) -> dict:
    return {"name": name, "value": value, "quote": quote, "line_no": line_no}


# --- number words: every spelling in the data file -------------------------------

NUMBER_DATA = yaml.safe_load((LANG_DIR / "numbers.yaml").read_text(encoding="utf-8"))["numbers"]
NUMBER_CELLS = [(int(float(value)), entry) for value, forms in NUMBER_DATA.items()
                for kind in ("whole", "prefix") for entry in forms.get(kind, [])]


@pytest.mark.parametrize(("value", "spelling"), NUMBER_CELLS, ids=[f"{v}-{s}" for v, s in NUMBER_CELLS])
def test_every_number_spelling_reads_as_its_number(value: int, spelling: str) -> None:
    assert value in numbers_in(spelling)


def test_number_words_inside_real_sentences() -> None:
    assert numbers_in("सिर्फ एक ही यूनिट है") == {1}        # second Hindi call, line said
    assert 3 in numbers_in("మూడున్నాయి అండి")              # Telugu ending joined to the number
    assert numbers_in("పదిహేను") == {15}                   # longest match: 15, not 10
    assert {20, 21} <= numbers_in("twenty one units")
    assert {20, 21} <= numbers_in("ఇరవై ఒకటి")
    assert numbers_in("we have ४ units") == {4}            # Devanagari digit
    assert numbers_in("अभी O positive PRBC अवेलेबल नहीं है, ज़ीरो यूनिट्स हैं अभी।") == {0}  # smoke run, 6 Dec
    assert numbers_in("జీరో యూనిట్స్ ఉన్నాయి") == {0}


def test_words_that_only_look_like_numbers_do_not_count() -> None:
    assert numbers_in("do you have it") == set()
    assert numbers_in("O negative ఉంది") == set()


# --- negation ------------------------------------------------------------------

@pytest.mark.parametrize("text", ["nahi hai", "नहीं है", "O negative లేదండి", "ఇవ్వలేము", "stock खत्म हो गया",
                                  "we don't have it", "no, sorry", "అయిపోయింది",
                                  "డీటెయిల్స్ లేకుండా రిజర్వ్ చేయలేమండి.",   # call 8a0e, 4 Dec
                                  "అలా హోల్డ్ చేయడం కుదరదండి", "ఇవ్వలేనండి", "we are unable to hold it"])
def test_says_no(text: str) -> None:
    assert negated(text)


@pytest.mark.parametrize("text", ["हां, अवेलेबल है", "O negative ఉంది", "yes we have it", "ठीक है",
                                  "రెడీగా ఉంది", "O negative available"])
def test_does_not_say_no(text: str) -> None:
    assert not negated(text)


# --- value checks ----------------------------------------------------------------

def spec(name: str):
    return next(f for f in AVAIL.facts + HOLD.facts if f.name == name)


def test_yes_no_values_must_agree_with_the_words() -> None:
    assert check_value(spec("available"), "yes", "हां, अवेलेबल है") == ""
    assert check_value(spec("available"), "no", "O negative లేదండి") == ""
    assert "say no" in check_value(spec("available"), "yes", "O negative లేదండి")
    assert "do not say no" in check_value(spec("available"), "no", "हां, अवेलेबल है")
    assert check_value(spec("available"), "maybe", "ठीक है") == "value must be yes or no"


def test_numbers_and_times_must_be_in_the_words() -> None:
    assert check_value(spec("units"), "1", "सिर्फ एक ही यूनिट है") == ""
    assert check_value(spec("units"), "2", "सिर्फ एक ही यूनिट है") == "the number is not in their words"
    assert check_value(spec("hold_until"), "4 pm", "shaam 4 baje tak") == ""
    assert check_value(spec("hold_until"), "16:00", "నాలుగు గంటల వరకు") == ""
    assert check_value(spec("hold_until"), "6 pm", "shaam 4 baje tak") == "the time is not in their words"


def test_hours_reads_12_and_24_hour_forms() -> None:
    assert hours("4 pm") == {4, 16}
    assert hours("16:00") == {4, 16}
    assert hours("evening") == set()


# --- grounding whole calls ---------------------------------------------------------

def test_second_hindi_call_is_confirmed_from_their_own_lines() -> None:
    lines = lines_of(("agent", "क्या आपके पास ओ नेगेटिव पैक्ड रेड ब्लड सेल्स अभी अवेलेबल हैं?"),
                     ("other", "हां, अवेलेबल है, मगर इतनी बार क्यों पूछ रहे हो?"),
                     ("agent", "<no content>"),
                     ("other", "सिर्फ एक ही यूनिट है।"),
                     ("agent", "क्या आप इस एक unit को हमारे लिए साइड में रख पाएँगे?"),
                     ("other", "ठीक है।"))
    proposed = {"outcome": "available", "language": "hi", "facts": [
        fact("available", "yes", "हां, अवेलेबल है", 2),
        fact("units", "1", "सिर्फ एक ही यूनिट है", 3),
        fact("hold_possible", "yes", "ठीक है", 5)]}
    result = ground(AVAIL, proposed, lines, "c1", Language.HINDI)
    assert result.outcome == Outcome.AVAILABLE
    assert all(f.confirmed for f in result.facts), [f.reason for f in result.facts]
    # The availability call no longer records a hold (enquiry only, 5 Dec), so that fact is dropped.
    assert result.summary_en == "Available. available: yes, units: 1."


def test_quoting_the_agent_is_never_confirmed() -> None:
    lines = lines_of(("agent", "हाँ भैया, ओ नेगेटिव पैक्ड रेड ब्लड सेल्स अभी अवेलेबल हैं?"),
                     ("other", "ओ नेगेटिव है क्या?"))
    proposed = {"outcome": "available", "language": "hi",
                "facts": [fact("available", "yes", "हाँ भैया, ओ नेगेटिव", 1)]}
    result = ground(AVAIL, proposed, lines, "c2", Language.HINDI)
    assert result.facts[0].reason == "line 1 is the agent's, not theirs"
    assert result.outcome == Outcome.UNCLEAR and result.model_outcome == Outcome.AVAILABLE


def test_available_without_a_confirmed_count_still_stands() -> None:
    """First Hindi call (4 Dec): "yes", then "the count is confidential" (builder's rule)."""
    lines = lines_of(("other", "हां।"), ("other", "वो कॉन्फिडेंशियल इनफॉरमेशन है, नहीं बता सकते।"))
    proposed = {"outcome": "available", "language": "hi", "facts": [fact("available", "yes", "हां", 1)]}
    assert ground(AVAIL, proposed, lines, "c3", Language.HINDI).outcome == Outcome.AVAILABLE


def test_not_available_needs_their_no() -> None:
    lines = lines_of(("other", "ఓ లేదు కానీ ఏవి ఉన్నాయి అది కావాలా?"))
    no = {"outcome": "not_available", "language": "te", "facts": [fact("available", "no", "ఓ లేదు", 1)]}
    assert ground(AVAIL, no, lines, "c4", Language.TELUGU).outcome == Outcome.NOT_AVAILABLE
    unbacked = {"outcome": "not_available", "language": "te", "facts": []}
    assert ground(AVAIL, unbacked, lines, "c4", Language.TELUGU).outcome == Outcome.UNCLEAR


def test_outcomes_no_fact_backs_stand_on_their_quoted_words() -> None:
    lines = lines_of(("other", "थोड़ा टाइम लगेगा। आप दूसरी बार फिर से कॉल करिए।"))
    proposed = {"outcome": "call_back_later", "language": "hi", "facts": [],
                "outcome_quote": "आप दूसरी बार फिर से कॉल करिए", "outcome_line_no": 1}
    assert ground(AVAIL, proposed, lines, "c5", Language.HINDI).outcome == Outcome.CALL_BACK_LATER
    unquoted = {"outcome": "call_back_later", "language": "hi", "facts": []}
    assert ground(AVAIL, unquoted, lines, "c5", Language.HINDI).outcome == Outcome.UNCLEAR


def test_a_hold_call_that_went_quiet_is_unclear_not_declined() -> None:
    """Hold call 1623 (6 Dec): they said only "Hello.", the line went quiet and they hung up;
    "declined" was shown as "did not agree to keep the units aside"."""
    lines = lines_of(("other", "Hello."), ("agent", "Raju కోసం 2 units పక్కన పెట్టగలరా అండి?"))
    proposed = {"outcome": "declined", "language": "te", "facts": [], "outcome_quote": "Hello.",
                "outcome_line_no": 1}
    assert ground(HOLD, proposed, lines, "c10", Language.TELUGU).outcome == Outcome.DECLINED  # quote is theirs
    proposed |= {"outcome_quote": "", "outcome_line_no": 0}
    assert ground(HOLD, proposed, lines, "c10", Language.TELUGU).outcome == Outcome.UNCLEAR


def test_a_call_nobody_spoke_on_is_no_answer() -> None:
    proposed = {"outcome": "available", "language": "te", "facts": []}
    assert ground(AVAIL, proposed, lines_of(("agent", "నమస్తే అండి")), "c6", Language.TELUGU).outcome \
        == Outcome.NO_ANSWER


def test_unknown_facts_and_outcomes_are_dropped() -> None:
    lines = lines_of(("other", "ठीक है"))
    proposed = {"outcome": "hold_confirmed", "language": "hi", "facts": [fact("price", "500", "ठीक है", 1)]}
    result = ground(AVAIL, proposed, lines, "c7", Language.HINDI)
    assert result.facts == [] and result.outcome == Outcome.UNCLEAR


def test_a_confirmed_duplicate_wins_over_an_unconfirmed_one() -> None:
    lines = lines_of(("other", "दो यूनिट हैं"))
    proposed = {"outcome": "available", "language": "hi", "facts": [
        fact("units", "2", "दो units", 1), fact("units", "2", "दो यूनिट हैं", 1)]}
    units = ground(AVAIL, proposed, lines, "c8", Language.HINDI).facts
    assert len(units) == 1 and units[0].confirmed


def test_hold_call_needs_a_confirmed_yes() -> None:
    lines = lines_of(("other", "ठीक है, शाम 4 बजे तक रखेंगे"))
    proposed = {"outcome": "hold_confirmed", "language": "hi", "facts": [
        fact("hold_confirmed", "yes", "ठीक है, शाम 4 बजे तक रखेंगे", 1),
        fact("hold_until", "16:00", "शाम 4 बजे तक", 1)]}
    result = ground(HOLD, proposed, lines, "c9", Language.HINDI)
    assert result.outcome == Outcome.HOLD_CONFIRMED and all(f.confirmed for f in result.facts)


def test_schema_offers_only_the_call_types_facts_and_outcomes() -> None:
    props = schema(AVAIL)["properties"]
    assert "unclear" not in props["outcome"]["enum"] and "hold_confirmed" not in props["outcome"]["enum"]
    assert props["facts"]["items"]["properties"]["name"]["enum"] == [f.name for f in AVAIL.facts]


def test_summary_lists_unconfirmed_facts_without_their_values() -> None:
    from backend.models import VerifiedFact

    facts = [VerifiedFact(name="units", value="2", quote="x", line_no=1, confirmed=False, reason="r")]
    assert summary(Outcome.UNCLEAR, facts) == "Unclear. Not confirmed: units."
