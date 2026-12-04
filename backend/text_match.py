"""Matching quoted words against what someone said, in any of the app's scripts.

Used during a call (a fact must quote the person) and after it (the grounding
check). It compares words, not meaning, and needs no model call.

This file stays plain ASCII: Indian-script ranges are written as code points.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# Devanagari and Telugu, as code points. Their vowel signs are combining marks,
# which a plain word pattern would split words on.
_INDIC_RANGES = f"{chr(0x0900)}-{chr(0x097F)}{chr(0x0C00)}-{chr(0x0C7F)}"
# The danda and double danda (the Devanagari full stops) sit inside that range but are
# punctuation: counted as letters, "tak" followed by a danda did not match "tak", and every
# short Hindi quote was refused on a real call.
_DANDAS = f"{chr(0x0964)}{chr(0x0965)}"
_NON_WORD = re.compile(rf"[{_DANDAS}]+|[^\w{_INDIC_RANGES}]+")
_NUMBER = re.compile(r"\d[\d,]*")

# Share of the quoted words that must appear in the line they are quoted from.
QUOTE_MATCH = 0.6
# Quotes this short must appear word for word.
SHORT_QUOTE_WORDS = 3


# Spellings of the same spoken word that transcripts and models mix freely. On the Hindi test
# call (4 Dec) the person's "haan" was transcribed with an anusvara and the model quoted it with
# a chandrabindu, so "available: yes" was refused four times.
_SAME_SOUND = str.maketrans({
    chr(0x0901): chr(0x0902),  # Devanagari chandrabindu -> anusvara
    chr(0x0C01): chr(0x0C02),  # Telugu arasunna -> anusvara
    chr(0x0949): chr(0x094B),  # Devanagari candra o sign (English "o") -> o sign
    chr(0x0911): chr(0x0913),  # Devanagari candra O -> O
    chr(0x093C): None,         # Devanagari nukta (z, f, ...): often dropped
    chr(0x200C): None,         # zero-width non-joiner
    chr(0x200D): None,         # zero-width joiner
})


def words(text: str) -> list[str]:
    """Lower-cased words, ignoring punctuation and spelling variants of the same sound."""
    text = unicodedata.normalize("NFD", text).translate(_SAME_SOUND)
    text = unicodedata.normalize("NFC", text.casefold())
    return [w for w in _NON_WORD.split(text) if w]


def quote_in_line(quote: str, line: str, threshold: float = QUOTE_MATCH) -> bool:
    """Whether most of the quoted words appear in the line. A short quote (three words
    or fewer) must appear in full: on a real call, a made-up three-word "will look at
    the issue" passed because two of its words were in "what is the issue?"."""
    quoted = words(quote)
    if not quoted:
        return False
    said = set(words(line))
    found = sum(w in said for w in quoted)
    if len(quoted) <= SHORT_QUOTE_WORDS:
        return found == len(quoted)
    return found / len(quoted) >= threshold


def numbers(text: str) -> set[int]:
    """Numbers written with digits, in any script, ignoring thousands separators."""
    found = set()
    for match in _NUMBER.findall(text):
        digits = match.replace(",", "")
        if digits:
            found.add(int(digits))
    return found


# --- number words and negation (build/LLD.md, section 9.3) ---------------------
# The words themselves are language data in backend/lang/*.yaml, not code.

LANG_DIR = Path(__file__).resolve().parent / "lang"


def _phrase(entry: Any) -> tuple[str, ...]:
    """A data-file entry as normalised words, so it compares like a transcript does."""
    return tuple(words(str(entry)))


@lru_cache
def _number_words() -> tuple[dict[tuple[str, ...], int], list[tuple[str, int]], frozenset[int]]:
    data = yaml.safe_load((LANG_DIR / "numbers.yaml").read_text(encoding="utf-8"))
    whole: dict[tuple[str, ...], int] = {}
    prefixes: list[tuple[str, int]] = []
    for key, forms in data["numbers"].items():
        value = int(float(key))  # "dhai" (2.5) reads as hour 2
        for entry in forms.get("whole", []):
            if phrase := _phrase(entry):
                whole[phrase] = value
        for entry in forms.get("prefix", []):
            if phrase := _phrase(entry):
                prefixes.append((phrase[0], value))
    prefixes.sort(key=lambda item: len(item[0]), reverse=True)  # longest first: 15 before 10
    return whole, prefixes, frozenset(int(t) for t in data.get("tens", []))


@lru_cache
def _negation_words() -> tuple[set[tuple[str, ...]], list[str]]:
    data = yaml.safe_load((LANG_DIR / "negation.yaml").read_text(encoding="utf-8"))
    whole = {p for entry in data.get("whole", []) if (p := _phrase(entry))}
    inside = [p[0] for entry in data.get("inside", []) if (p := _phrase(entry))]
    return whole, inside


def _phrase_at(said: list[str], i: int, phrases: Iterable[tuple[str, ...]]) -> tuple[str, ...] | None:
    return next((p for p in phrases if tuple(said[i:i + len(p)]) == p), None)


def _word_numbers(said: list[str]) -> list[int | None]:
    """The number each word stands for, or None."""
    whole, prefixes, _ = _number_words()
    values: list[int | None] = []
    for i, word in enumerate(said):
        phrase = _phrase_at(said, i, whole)
        if phrase is not None:
            values.append(whole[phrase])
            continue
        values.append(next((v for prefix, v in prefixes if word.startswith(prefix)), None))
    return values


def numbers_in(text: str) -> set[int]:
    """Every number in the text: digits in any script, and number words in English,
    Hindi and Telugu (both scripts). "twenty one" also gives 21."""
    found = numbers(text)
    said = words(text)
    values = _word_numbers(said)
    tens = _number_words()[2]
    for i, value in enumerate(values):
        if value is None:
            continue
        found.add(value)
        following = values[i + 1] if i + 1 < len(values) else None
        if value in tens and following is not None and 1 <= following <= 9:
            found.add(value + following)
    return found


def negated(text: str) -> bool:
    """Whether the text says no, not, or none left, in any of the app's languages."""
    whole, inside = _negation_words()
    said = words(text)
    if any(_phrase_at(said, i, whole) for i in range(len(said))):
        return True
    return any(part in word for word in said for part in inside)
