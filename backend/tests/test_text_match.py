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


def test_spelling_variants_of_the_same_sound_match() -> None:
    """Hindi test call (4 Dec): "haan" said with an anusvara, quoted with a chandrabindu."""
    haan_anusvara = "\u0939\u093e\u0902\u0964"      # the transcript, with a danda
    haan_chandrabindu = "\u0939\u093e\u0901"        # the model's quote
    assert quote_in_line(haan_chandrabindu, haan_anusvara)
    assert quote_in_line("\u0935\u0949\u0907\u0938", "\u0935\u094b\u0907\u0938")  # voice, candra o vs o
    assert quote_in_line("\u091c\u093c\u0930\u0942\u0930", "\u091c\u0930\u0942\u0930")  # zaroor with and without nukta
    assert not quote_in_line("\u0928\u0939\u0940\u0902", haan_anusvara)          # "nahin" is still not "haan"