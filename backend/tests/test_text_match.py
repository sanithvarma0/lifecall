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

def test_a_quote_in_english_matches_the_same_words_in_telugu_script() -> None:
    """Call ae31 (6 Dec): "5 units" and "five units" were refused against "ఫైవ్ యూనిట్స్",
    so the units fact was never recorded and the agent said its goodbye twice."""
    line = "ఇప్పుడు ఫైవ్ యూనిట్స్ అవైలబుల్ ఉన్నాయండి."
    assert quote_in_line("5 units", line)
    assert quote_in_line("five units", line)
    assert quote_in_line("5 units", "టోటల్ 5 యూనిట్స్ అవైలబుల్ గా ఉన్నాయి.")
    assert quote_in_line("2 units", "दो यूनिट्स हैं")


def test_a_different_number_or_a_missing_word_still_does_not_match() -> None:
    line = "ఇప్పుడు ఫైవ్ యూనిట్స్ అవైలబుల్ ఉన్నాయండి."
    assert not quote_in_line("6 units", line)
    assert not quote_in_line("5 bottles", line)
    assert not quote_in_line("units", "మీకు ఎన్ని కావాలి?")


def test_a_phone_goodbye_is_found_in_each_language_and_thanks_alone_is_not_one() -> None:
    from backend.text_match import says_goodbye
    assert says_goodbye("సరే అండి, చూసినందుకు thanks. ఉంటానండి.")
    assert says_goodbye("లేనందుకు thanks అండి, ఉంటాను")
    assert says_goodbye("ठीक है जी, thank you। नमस्ते।")
    assert says_goodbye("Okay, thank you, bye.")
    # Simulated call 134e (6 Dec) and the Omega call (5 Dec) ended on these, with no goodbye:
    assert not says_goodbye("సరే అండి, డాక్టర్ రిక్విజిషన్ ఫామ్ తీసుకొని రమ్మన్నారు కదా. థాంక్స్ అండి.")
    assert not says_goodbye("సరే అండి, డాక్టర్ గారు O negative అడిగారు. మీ దగ్గర లేనందుకు థాంక్స్ అండి.")
    assert not says_goodbye("అవి ఎప్పుడూ ఉంటాయి")  # "they will be there", not a goodbye
