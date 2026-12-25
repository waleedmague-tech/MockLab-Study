"""Conservative exact checks for simultaneous events and sequential consumption."""

import math
import re
from fractions import Fraction

_TIME = r"(?:seconds?|minutes?|hours?|days?|weeks?)"
_PERIOD = r"[1-9][0-9]{0,4}"
_EVENT = (r"(?:rings?|chimes?|flashes|flash|blinks?|beeps?|sounds?|starts?|"
          r"leaves?|departs?|arrives?|runs?|meets?|occurs?|repeats?|go(?:es)? off)")
_SYNC = r"(?:together|at the same time|simultaneously|in sync|at once)"
_WORDS = "one two three four five six seven eight nine ten eleven twelve".split()
_DENOM = "half third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
_PART = re.compile(
    r"(?<![\w./-])(?:([1-9][0-9]{0,3})\s*/\s*([1-9][0-9]{0,3})|([1-9][0-9]?)\s*%|"
    rf"(?:(a|{'|'.join(_WORDS)})[ -])?(quarter|{'|'.join(_DENOM)})s?)(?![\w./-])")
_ACTION = (r"(?:reads?|uses?|used|eats?|ate|spends?|spent|removes?|removed|takes?|took|"
           r"drinks?|drank|sells?|sold|donates?|donated|completes?|completed|"
           r"consumes?|consumed|discards?|discarded|gives? away|gave away|finishes|finished)")


def _events(body: str, question: str) -> tuple[str, str] | None:
    ask = re.fullmatch(rf"(?:in )?how many ({_TIME}) (.+)", question)
    if (not ask or not re.search(rf"\b{_SYNC}\b|(?:next|another) simultaneous\b", ask[2])
            or not re.search(r"\b(?:next|again|until|before)\b", ask[2])
            or not re.search(rf"\b{_EVENT} {_SYNC}\b", body)
            or re.search(r"\b(?:later|earlier|after|delay|apart|offset|except|stops?|midnight)\b", body)
            or re.search(r"\d|\b(?:second|third|fourth) time\b|"
                         r"\b(?:twice|thrice|times|later|after|earlier|apart|separately)\b", ask[2])):
        return None
    unit = ask[1].rstrip("s")
    # Every numeric interval must have the requested unit and belong to one cycle.
    if any(t.rstrip("s") != unit for t in re.findall(rf"\b{_TIME}\b", body)):
        return None
    pair = re.search(rf"\bevery ({_PERIOD})(?: {_TIME})? and ({_PERIOD}) {_TIME}\b", body)
    if pair:
        periods = list(map(int, pair.groups()))
    else:
        periods = [int(s) for s in re.findall(rf"\bevery ({_PERIOD}) {_TIME}\b", body)]
    if (len(periods) not in (2, 3) or len(re.findall(r"\d+", body)) != len(periods)
            or re.search(r"[\d][.,]\d|[-+]\d", body)
            or len(periods) == 2 and re.search(r"\bthree\b", body)
            or len(periods) == 3 and re.search(r"\btwo\b", body)):
        return None
    result = math.lcm(*periods)
    # Visit the slowest event's ticks in order so the first match is provably earliest.
    step = max(periods)
    for tick in range(step, step * 20001, step):
        if all(tick % interval == 0 for interval in periods):
            if tick == result:
                return str(result), f"LCM of {periods} confirmed by the first shared {unit} tick."
            break
    return None


def _fraction(match: re.Match) -> Fraction | None:
    number, divisor, percent, word, denom = match.groups()
    if number:
        value = Fraction(int(number), int(divisor))
    elif percent:
        value = Fraction(int(percent), 100)
    else:
        if not word and denom not in ("half", "quarter"):
            return None
        n = 1 if word in (None, "a") else _WORDS.index(word) + 1
        value = Fraction(n, 4 if denom == "quarter" else _DENOM.index(denom) + 2)
    return value if 0 < value < 1 else None


def _remaining(body: str, question: str) -> tuple[str, str] | None:
    ask = re.fullmatch(
        r"how many ([a-z]{2,24}) (?:remain(?: unread)?|are (?:still )?"
        r"(?:left(?: unread| to read)?|remaining|unread|unused|unspent)|"
        r"does [a-z]+ have left)", question)
    if ask:
        unit = ask[1].removesuffix("s")
    elif question in ("how much money is left", "how much money remains"):
        unit = "dollar"
    else:
        return None
    steps = re.split(r"[,.;]? (?:and )?then ", body)
    if len(steps) != 2 or re.search(r"\b(?:twice|again|extra|original|additional|each|another)\b", body):
        return None
    parts = [list(_PART.finditer(s)) for s in steps]
    if any(len(p) != 1 for p in parts):
        return None
    first, second = (p[0] for p in parts)
    a, b = _fraction(first), _fraction(second)
    if not a or not b:
        return None
    before = steps[0][:first.start()].strip()
    after = steps[0][first.end():].strip()
    action = steps[1][:second.start()].strip()
    remainder = steps[1][second.end():].strip()
    if not re.search(rf"\b{_ACTION}$", before):
        return None
    if action and not re.fullmatch(rf"(?:(?:she|he|they) )?{_ACTION}", action):
        return None
    if not re.fullmatch(
            rf"(?:of )?(?:(?:the )?(?:remaining {unit}s?|remainder|rest|{unit}s? left)|"
            r"what (?:is|was) left)", remainder):
        return None
    number = r"([1-9][0-9]{0,8})"
    amount = rf"{number}[ -]{unit}s?\b"
    if unit == "dollar":
        amount = rf"(?:{amount}|\${number}\b)"
    quantities = list(re.finditer(rf"(?<![\w./+-]){amount}", before + " " + after))
    if len(quantities) != 1 or len(re.findall(r"\d+", before + after)) != 1:
        return None
    total = int(next(n for n in quantities[0].groups() if n))
    # The first fraction must apply to the given amount, or refer back to it.
    if re.search(r"\d", after):
        item = r"(?: book| novel| report| document)?" if unit == "page" else ""
        if not re.fullmatch(rf"(?:of )?(?:(?:a|an|the|her|his|their) )?{amount}{item}", after):
            return None
    elif not re.fullmatch(rf"(?:of (?:it|them|(?:the )?{unit}s?|the book|the total))?", after):
        return None
    # Method one computes the remaining share directly, as an exact fraction.
    answer = total * (1 - a) * (1 - b)
    # Method two subtracts the quantities used, checking whole units each time.
    balance = total
    for share in (a, b):
        consumed, leftover = divmod(balance * share.numerator, share.denominator)
        if leftover:
            return None
        balance -= consumed
    if answer != balance:
        return None
    return str(balance), f"Remaining shares for {a} then {b} verified by subtracting each use from {total}."


def check_word_problem(prompt: str) -> tuple[str, str] | None:
    """Return an exact integer and a verification note, or abstain."""
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= 512:
        return None
    text = " ".join(prompt.lower().replace("‑", "-").replace("⁄", "/").split()).rstrip("?.")
    if re.search(r"\b(?:no|never|not|except|approximately|about|nearly|rounded)\b|n't", text):
        return None
    match = re.fullmatch(r"(.+?)[.,;]? ((?:in )?how (?:many|much) .+)", text)
    if not match:
        return None
    body, question = match.groups()
    return _events(body, question) if "every " in body else _remaining(body, question)
