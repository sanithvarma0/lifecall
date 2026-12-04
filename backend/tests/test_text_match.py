"""Tests for quote matching (from AgentHire). Number words come in the verifier block."""

from __future__ import annotations

from backend.text_match import numbers, quote_in_line, words


def test_words_ignore_punctuation_and_case() -> None:
    assert words("Yes, THREE units.") == ["yes", "three", "units"]


def test_short_quotes_must_appear_in_full() -> None:
    assert quote_in_line("three units", "yes we have three units")
    assert not quote_in_line("four units", "yes we have three units")


def test_long_quotes_need_most_of_their_words() -> None:
    line = "we have two units of O negative and can keep them till 2 pm"
    assert quote_in_line("we can keep them till 2 pm", line)
    assert not quote_in_line("we will reserve everything for you tonight", line)


def test_hindi_quote_with_danda_matches() -> None:
    line = "दो यूनिट है।"  # "do unit hai" with a danda
    assert quote_in_line("दो यूनिट है", line)


def test_numbers_read_digits_only_for_now() -> None:
    assert numbers("2 units, hold till 14:00, cost 1,200") == {2, 14, 0, 1200}
