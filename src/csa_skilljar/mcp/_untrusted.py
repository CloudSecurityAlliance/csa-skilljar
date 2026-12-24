"""Make hidden characters visible in everything a tool returns (#113).

Course and learner text is written by other people. JSON escaping stops a value from forging a
field, but it carries characters that are invisible or that act on a terminal: the client turns
`\\u001b` back into a live escape, which can erase the line above, where a warning would be.
The model and the person then see different text, and every other safeguard assumes they see
the same.

Applied once, in `_tools._base.translate_errors`, which every tool passes through, so a tool
added tomorrow is covered. Ported from csa-google-gmail-calendar, plus the tag characters.
Characters are replaced, never dropped: a result that silently differed from what Skilljar
said would be wrong about the record.
"""
from __future__ import annotations

import re
from typing import Any

_REPLACED = "\N{REPLACEMENT CHARACTER}"

# Control characters become their visible pictures, so ESC shows as one symbol. Tab, newline
# and a carriage return before a newline are ordinary content; one on its own overwrites the
# line it is on.
_DEFUSE = {code: chr(0x2400 + code) for code in range(0x20) if code not in (0x09, 0x0A, 0x0D)}
_DEFUSE[0x7F] = "\N{SYMBOL FOR DELETE}"
# The second set of controls. U+009B alone starts a terminal command on some terminals.
_DEFUSE |= dict.fromkeys(range(0x80, 0xA0), _REPLACED)
# Direction overrides, which reorder what follows (`evil` + U+202E + `gnp.exe` shows as
# `evilexe.png`), and a byte-order mark in the middle of text.
_DEFUSE |= dict.fromkeys((0x202D, 0x202E, 0xFEFF), _REPLACED)

# Tag characters are an invisible copy of ASCII: a whole instruction can be hidden in them. The
# one ordinary use is three flags (England, Scotland, Wales): a black flag, tags, an end mark.
_FLAGS = "|".join("\U0001F3F4" + "".join(chr(0xE0000 + ord(c)) for c in place) + "\U000E007F"
                  for place in ("gbeng", "gbsct", "gbwls"))
_TAGS = re.compile(f"({_FLAGS})|[\U000E0000-\U000E007F]")
_BARE_RETURN = re.compile(r"\r(?!\n)")


def neutralise(text: str) -> str:
    """`text` with hidden and terminal-control characters made visible and inert."""
    text = _BARE_RETURN.sub("\N{SYMBOL FOR CARRIAGE RETURN}", text.translate(_DEFUSE))
    return _TAGS.sub(lambda m: m[1] or _REPLACED, text)


def scrub(value: Any) -> tuple[Any, int]:
    """A tool result with every string neutralised, and how many strings changed.

    Containers are rebuilt, not changed in place. Keys are covered as well as values.
    """
    changed = 0

    def walk(v: Any) -> Any:
        nonlocal changed
        if isinstance(v, str):
            clean = neutralise(v)
            changed += clean != v
            return clean
        if isinstance(v, dict):
            return {walk(k): walk(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [walk(x) for x in v]
        return v
    return walk(value), changed
