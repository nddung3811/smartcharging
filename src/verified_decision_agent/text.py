"""Deterministic unicode tokenisation shared by M4.2 grounding and reply catalogues."""

from __future__ import annotations

import re

_TOKEN_PATTERN = re.compile(r"[^\W_]+")


def tokenize(text: str) -> tuple[str, ...]:
    """Return case-folded word tokens; punctuation and underscores are separators."""
    return tuple(match.group(0).casefold() for match in _TOKEN_PATTERN.finditer(text))


def phrase_starts(tokens: tuple[str, ...], phrase: tuple[str, ...]) -> tuple[int, ...]:
    """Return every index at which phrase begins as a contiguous token subsequence."""
    span = len(phrase)
    if span == 0 or span > len(tokens):
        return ()
    return tuple(index for index in range(len(tokens) - span + 1) if tokens[index : index + span] == phrase)


def contains_digit(text: str) -> bool:
    """Return whether project-authored wording carries any numeric character."""
    return any(character.isdigit() for character in text)
