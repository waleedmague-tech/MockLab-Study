"""Source-checked percentage questions with independent inverse checks."""

import re
from fractions import Fraction

_NUM = r"[0-9]{1,12}(?:\.[0-9]{1,8})?"
_PERCENT = re.compile(rf"(?<![\w.,+-])({_NUM})\s*%")
_COUNT = r"(?<![\w.,+-])([0-9]{1,12})"
_CTR = r"(?:\bctr\b|\bclick[- ]through rate\b)"
_DEFINITION = re.compile(
    _CTR + r"(?:\s*\(ctr\))?\s*(?:[,=:|–-]|is|means)?\s*(?:the )?(?:%|percent(?:age)?) of (?:e-?mail )?"
    r"recipients (?:who|that) click(?:ed)?\b")
_CTR_QUESTION = re.compile(
    r"(?:what is|calculate|find) (?:(?:the|its|this) )?(?:e-?mail )?" + _CTR + r"[?.]?$")
_COMPLEMENT = re.compile(
    rf"(?:if )?(?P<part>[a-z][a-z -]{{0,65}}) (?:accounts? for|makes? up|represents?|constitutes?) "
    rf"{_NUM}\s*% of (?P<total>[a-z][a-z -]{{0,65}})[,.] (?:what|which) "
    r"(?:fraction|share|percent(?:age)?) (?:remains? outside|is outside|is left outside|is not) "
    r"(?P=part)[?.]?")
_SCALE = 10**8


def _fixed(number: str) -> int:
    whole, _, tail = number.partition(".")
    return int(whole) * _SCALE + int(tail.ljust(8, "0"))


def _normalize(text: str) -> str:
    text = " ".join(text.lower().replace("’", "'").replace("‑", "-").split())
    return re.sub(r"(?<=[0-9]),(?=[0-9]{3}\b)", "", text)


def _supports(source: str, text: str, values: list[str]) -> bool:
    # Require overlap with the topic as well as the stated percentages.
    words = set(re.findall(r"[a-z]{4,}", text))
    words -= set("what many from points percentage share remains outside fraction accounts "
                 "gain rose increased decrease percent total amount other".split())
    if not words.intersection(re.findall(r"[a-z]{4,}", source)):
        return False
    numbers = [_fixed(v) for v in _PERCENT.findall(source)]
    return all(_fixed(v) in numbers for v in values)


def double_check(prompt: str, choices: list[str], passages: list[str]) -> tuple[list[str], int, str] | None:
    """Compare every alternative by rational arithmetic and fixed-point reconstruction."""
    if (not isinstance(prompt, str) or len(prompt) > 512
            or not isinstance(choices, list) or not 2 <= len(choices) <= 26
            or not isinstance(passages, list) or not 1 <= len(passages) <= 32):
        return None
    text = _normalize(prompt)
    values = _PERCENT.findall(text)
    if any(Fraction(n) > 100 for n in values):
        return None
    suffix = r"\s*%"
    if _CTR_QUESTION.search(text) and re.search(r"\be-?mail\b", text) and not values:
        # A count of click events can include repeat clicks by one recipient.
        if re.search(r"\b(?:no|not|never|without|repeat\w*|multiple|clicks|excluding|except)\b|n't\b",text):
            return None
        recipients = re.findall(_COUNT + r" recipients\b", text)
        clicks = re.findall(_COUNT + r" click(?:ed)?\b", text)
        opens = re.findall(_COUNT + r" open(?:s|ed)?\b", text)
        if (len(recipients) != 1 or len(clicks) != 1 or len(opens) > 1
                or len(re.findall(r"\d+", text)) != 2 + len(opens)):
            return None
        total, clicked = int(recipients[0]), int(clicks[0])
        if not total or not clicked <= int(opens[0] if opens else total) <= total:
            return None
        target = Fraction(100 * clicked, total)
        inverse = lambda n: n * total == 100 * clicked * _SCALE
        note = f"E-mail CTR uses recipients. {clicked} clicks / {total} recipients, checked by multiplication."
        supports = lambda p: _DEFINITION.search(p) and re.search(r"\be-?mail\b", p)
    elif len(values) == 1 and (share := _COMPLEMENT.fullmatch(text)):
        # Require the same named group on both sides, with an affirmative premise.
        if re.search(r"\b(?:no|not|without|outside|excluding|except|less|more)\b",share["part"]+" "+share["total"]):
            return None
        base = values[0]
        target = 100 - Fraction(base)
        inverse = lambda n: n + _fixed(base) == 100 * _SCALE
        note = f"Complement of {base}%, checked by adding each candidate back to the stated share."
        supports = lambda p: any(share["part"] in clause and share["total"] in clause
                                 and _supports(clause,text,values) and len(_PERCENT.findall(clause))==1
                                 and not re.search(r"\b(?:not|outside|excluding|except)\b",clause)
                                 for clause in re.split(r"[.;!?]\s+",p))
    elif (len(values) == 2 and text.count("%") == 2
          and re.search(r"(?:how many percentage[- ]points? did (?:it|they) (?:gain|lose|rise|fall|increase|decrease)"
                        r"|what is the (?:difference in percentage points|percentage[- ]point difference))[?.]?$",text)
          and re.search(rf"\bfrom {_NUM}\s*% to {_NUM}\s*%", text)):
        start, end = values
        delta = Fraction(end) - Fraction(start)
        if (re.search(r"\b(?:no|not|never|except|excluding)\b|n't\b",text)
                or len(re.findall(_NUM,text))!=2
                or delta < 0 and re.search(r"\b(?:gain|rise|rose|grew|increase|increased)\b", text)
                or delta > 0 and re.search(r"\b(?:lose|fall|fell|loss|decrease|decreased)\b", text)):
            return None
        if delta < 0 and not re.search(r"\b(?:lose|fall|fell|loss|decrease|decreased|difference)\b", text):
            return None
        target = abs(delta)
        low, high = sorted(map(_fixed, values))
        inverse = lambda n: low + n == high
        note = f"Percentage-point difference from {start}% to {end}%, checked by reconstructing the higher share."
        supports = lambda p: _supports(p, text, values)
        suffix = r"(?:\s*percentage points?|\s*pp)?"
    else:
        return None
    source = next((i for i, p in enumerate(passages, 1)
                   if isinstance(p, str) and len(p) <= 16384 and supports(_normalize(p))), None)
    if source is None:
        return None
    matches = []
    for i, raw in enumerate(choices):
        if not isinstance(raw, str) or len(raw) > 64:
            return None
        match = re.fullmatch(rf"({_NUM}){suffix}", _normalize(raw))
        if not match:
            return None
        direct = Fraction(match[1]) == target
        if direct != inverse(_fixed(match[1])):
            return None
        if direct:
            matches.append(chr(65 + i))
    return (matches, source, note) if len(matches) == 1 else None
