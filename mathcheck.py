"""Small, bounded exact-arithmetic verifier for text read from exam screenshots.

Only explicit patterns are accepted. No page text is interpreted as Python.
The arithmetic parser carries (slope, constant) pairs for affine expressions in x.
"""

import ast
import math
import re
from fractions import Fraction as F

_NUMBER = r"(?:[0-9]{1,28}(?:\.[0-9]{1,20})?|\.[0-9]{1,20})"
_SIGNED = rf"[+-]?{_NUMBER}"
_TOKEN = re.compile(rf"{_NUMBER}|sqrt|[x()+*/^-]")
_REPLACE = str.maketrans({"−": "-", "×": "*", "÷": "/", "∙": "*", "·": "*",
                          "⁄": "/", "²": "^2", "³": "^3", "√": "sqrt",
                          "≤": "<=", "≥": ">=", "≠": "!=", "％": "%"})
_COMPARISONS = {"=": lambda a, b: a == b, "!=": lambda a, b: a != b,
                "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
                ">": lambda a, b: a > b, ">=": lambda a, b: a >= b}
_INTRO = re.compile(
    r"^(?:(?:what is|find|calculate|evaluate|compute)(?: the value of| the expression)?|"
    r"solve(?: for x| the equation)?|simplify|is|true or false)"
    r"(?:\s*[:?,]\s*|\s+)", re.I)
_DECIMAL = re.compile(r"(?:(?:write|convert|express|give) )?(.+?)[,]? (?:as|to) a decimal")


def _normalize(text: str) -> str:
    if not isinstance(text, str) or len(text) > 512:
        raise ValueError("Bad text or size")
    return " ".join(text.casefold().translate(_REPLACE).split())


def _bounded(value: F) -> F:
    if max(value.numerator.bit_length(), value.denominator.bit_length()) > 256:
        raise ValueError("Number out of range")
    return value


def _literal(text: str) -> F | None:
    """A number, fraction, or explicit percentage. Reject approximate values."""
    match = re.fullmatch(rf"({_SIGNED})(?:\s*/\s*({_SIGNED}))?\s*(%)?", text)
    if match:
        a, b, percent = match.groups()
        if not (b and F(b) == 0):
            return _bounded(F(a) / F(b or 1) / (100 if percent else 1))
    return None


def equivalent(a: str, b: str) -> bool:
    """Compare nonempty short responses. Never compare by rounded float value."""
    try:
        left, right = _normalize(a), _normalize(b)
        if left == right:
            return bool(left)
        n = _literal(left)
        return n is not None and n == _literal(right)
    except (ValueError, ArithmeticError):
        return False


class _Parser:
    def __init__(self, text: str):
        self.tokens = []
        self.i = 0
        text = text.replace("**", "^")
        pos = 0
        while pos < len(text):
            if text[pos] == " ":
                pos += 1
                continue
            m = _TOKEN.match(text, pos)
            if not m or len(self.tokens) >= 96:
                raise ValueError("Unsupported expression")
            self.tokens.append(m[0])
            pos = m.end()
        self.tokens.append("")

    def take(self, *symbols: str) -> str:
        value = self.tokens[self.i]
        if value in symbols:
            self.i += 1
            return value
        return ""

    def parse(self) -> tuple[F, F]:
        result = self.sum()
        if self.tokens[self.i]:
            raise ValueError("Unconsumed input")
        return result

    def sum(self) -> tuple[F, F]:
        a, b = self.product()
        while op := self.take("+", "-"):
            c, d = self.product()
            sign = 1 if op == "+" else -1
            a, b = _bounded(a + sign * c), _bounded(b + sign * d)
        return a, b

    def product(self) -> tuple[F, F]:
        a, b = self.factor()
        while op := self.take("*", "/"):
            c, d = self.factor()
            if op == "/":
                if c:
                    raise ValueError("Variable in denominator")
                a, b = _bounded(a / d), _bounded(b / d)
            else:
                if a and c:
                    raise ValueError("Nonlinear term")
                a, b = _bounded(a * d + b * c), _bounded(b * d)
        return a, b

    def factor(self) -> tuple[F, F]:
        if sign := self.take("+", "-"):
            a, b = self.factor()
            return (-a, -b) if sign == "-" else (a, b)
        if self.take("("):
            a, b = self.sum()
            if not self.take(")"):
                raise ValueError("Missing parenthesis")
        elif self.take("sqrt"):
            a, b = self.factor()
            if a or b < 0:
                raise ValueError("Unsupported root")
            root = F(math.isqrt(b.numerator), math.isqrt(b.denominator))
            if root * root != b:
                raise ValueError("Inexact root")
            return F(0), root
        elif self.take("x"):
            a, b = F(1), F(0)
        else:
            b = F(self.tokens[self.i])
            self.i += 1
            a = F(0)
            if self.take("x"):
                a, b = b, F(0)
        if self.take("^"):
            c, d = self.factor()
            if a or c or d.denominator != 1 or abs(d) > 32 or b == d == 0:
                raise ValueError("Unsupported power")
            b = _bounded(b ** int(d))
        return a, b


def _statement(text: str) -> tuple[str, bool]:
    text = text.rstrip("?. ").strip()
    tf = text.startswith(("true or false", "is "))
    text = _INTRO.sub("", text, count=1).strip()
    text = re.sub(r"^x(?: (?:if|when|in)\s+|\s*:\s*)", "", text)
    text = re.sub(r"(?<=[0-9])\s*x\s*(?=[0-9])", "*", text)
    if "x" in text and text.count("=") == 1 and "/" not in text:
        text = re.sub(r"(?<=[0-9])\s*\(", "*(", text)
    if text.endswith("="):
        text = text[:-1].strip()
    if tf and not re.search(r"[=<>]| (?:is|equals) ", text):
        raise ValueError("Missing comparison")
    return text, tf


def _group_percent(text: str) -> F | None:
    """Two explicitly counted groups with an unambiguous part and whole."""
    match = re.fullmatch(
        r"(?:a |an |the )?([a-z]+(?: [a-z]+){0,2}) (?:has|contains|holds|includes) "
        r"([0-9]{1,12}) ([a-z]+)(?: ([a-z]+))? and ([0-9]{1,12}) ([a-z]+)(?: ([a-z]+))?"
        r"[.] what percent(?:age)?(?: of (?:the )?([a-z]+))? (?:are|is) ([a-z]+)(?: ([a-z]+))?",
        text)
    if not match:
        return None
    owner, n1, first, unit1, n2, second, unit2, whole, target, unit = match.groups()
    if (first == second or unit1 and unit1 != unit2 or unit and unit != unit2
            or whole not in {None, "them", owner, unit2} or target not in {first, second}):
        raise ValueError("Ambiguous group or total")
    return F(int(n1 if target == first else n2), int(n1) + int(n2))


def _calculate(text: str) -> tuple[F | bool, str]:
    """Return an exact answer plus its presentation (number, percent, or x)."""
    text, tf = _statement(text)
    decimal = _DECIMAL.fullmatch(text)
    if decimal and not tf:
        value = _literal(decimal[1])
        if value is None:
            a, value = _Parser(decimal[1]).parse()
            if a or "x" in decimal[1]:
                raise ValueError("Unresolved variable")
        if "/" in _render(value):
            raise ValueError("Rounding required")
        return value, "decimal"
    group = _group_percent(text)
    if group is not None:
        return group, "percent"
    change = re.fullmatch(
        rf"(?:the )?percent(?:age)? (increase|decrease) from ({_NUMBER}) to ({_NUMBER})", text)
    if change:
        start, end = F(change[2]), F(change[3])
        delta = (end - start) if change[1] == "increase" else (start - end)
        if not start or delta < 0:
            raise ValueError("Undefined or inconsistent percentage")
        return delta / start, "percent"
    match = re.fullmatch(rf"({_SIGNED})\s*(?:%|percent) of ({_SIGNED})", text)
    if match:
        return F(match[1]) * F(match[2]) / 100, "number"
    match = re.fullmatch(rf"({_SIGNED}) is what percent(?:age)? of ({_SIGNED})", text)
    if match:
        return F(match[1]) / F(match[2]), "percent"
    match = re.fullmatch(r"(?:the )?(mean|arithmetic mean|average|median|range) of (.+)", text)
    if match:
        series = match[2].replace(", and ", ", ").replace(" and ", ", ")
        if re.search(r"[0-9],[0-9]{3}(?:,|$)", series):
            raise ValueError("Ambiguous thousands separator")
        numbers = [v.strip() for v in series.split(",")]
        if not 2 <= len(numbers) <= 48 or not all(re.fullmatch(_SIGNED, v) for v in numbers):
            raise ValueError("Invalid data series")
        values = sorted(map(F, numbers))
        count = len(values)
        if match[1] == "range":
            return values[-1] - values[0], "number"
        if match[1] == "median":
            return (values[count // 2] + values[(count - 1) // 2]) / 2, "number"
        return sum(values, F(0)) / count, "number"
    text = re.sub(rf"^(?:the )?square root of ({_NUMBER})$", r"sqrt(\1)", text)
    for term, symbol in (("is greater than", ">"), ("is less than", "<"),
                         ("is equal to", "="), ("equals", "="), ("is", "=")):
        text = text.replace(" " + term + " ", symbol)
    parts = re.split(r"(!=|<=|>=|[=<>])", text)
    a, b = _Parser(parts[0]).parse()
    if len(parts) == 1:
        if "x" in text or tf or (_literal(text) is not None and "/" not in text):
            raise ValueError("Incomplete problem")
        return b, "number"
    if len(parts) != 3:
        raise ValueError("Chained relation")
    c, d = _Parser(parts[2]).parse()
    if "x" in text:
        if tf or parts[1] != "=" or a == c:
            raise ValueError("Not a unique equation")
        x = _bounded((d - b) / (a - c))
        if a * x + b != c * x + d:
            raise ValueError("Verification failed")
        return x, "x"
    return _COMPARISONS[parts[1]](b, d), "bool"


def _render(number: F) -> str:
    # Use decimals only when they terminate exactly in twelve places or less.
    for places in range(13):
        scaled = number * 10**places
        if scaled.denominator == 1:
            if not places:
                return str(scaled.numerator)
            digits = str(abs(scaled.numerator)).zfill(places + 1)
            sign = "-" if number < 0 else ""
            return sign + digits[:-places] + "." + digits[-places:]
    return str(number)


def _property_choices(text: str, options: list[str]) -> list[str] | None:
    """Recognize a closed set of exact predicates, never an arbitrary substring."""
    question = re.fullmatch(
        r"which (?:of (?:these|the following) )?(?:(?:number|integer|value|fraction)s? )?"
        r"(is|are) (.+)", text)
    instruction = re.fullmatch(
        r"(?:choose|select|identify) (?:all (?:the )?|the )?"
        r"(?:(?:numbers|integers|values|fractions) (?:that are )?)?(.+)", text)
    if question:
        plural, criterion = question[1] == "are", question[2]
    elif instruction:
        criterion = instruction[1]
        plural = " all " in text or bool(re.search(r"\b(?:primes|squares|numbers|integers|"
                                                   r"values|fractions|multiples|factors)\b", text))
    else:
        return None
    numbers = [_literal(option) for option in options]
    if not numbers or None in numbers:
        return None
    criterion = re.sub(r"^(?:a |an |the )", "", criterion)
    criterion = re.sub(r" (?:number|integer|fraction|value)s?$", "", criterion)
    relation = re.fullmatch(
        r"(greater than|larger than|less than|smaller than|equal to|equivalent to) (.+)", criterion)
    divisor = re.fullmatch(r"(divisible by|multiples? of|factors? of) ([1-9][0-9]{0,10})", criterion)
    matches = []
    for index, value in enumerate(numbers):
        if criterion in {"largest", "greatest", "highest", "smallest", "least", "lowest",
                         "larger", "greater", "smaller"}:
            if criterion in {"larger", "greater", "smaller"} and len(numbers) != 2:
                return None
            smallest = criterion in {"smallest", "least", "lowest", "smaller"}
            matched = value == (min(numbers) if smallest else max(numbers))
        elif relation:
            target = _literal(relation[2])
            if target is None:
                return None
            if relation[1] in {"greater than", "larger than"}:
                matched = value > target
            elif relation[1] in {"less than", "smaller than"}:
                matched = value < target
            else:
                matched = value == target
        else:
            if value.denominator != 1:
                return None
            n = value.numerator
            if criterion in {"prime", "primes"}:
                if n > 100_000_000:
                    return None
                matched = n >= 2 and all(n % i for i in range(2, math.isqrt(n) + 1))
            elif criterion in {"even", "odd"}:
                matched = n % 2 == int(criterion == "odd")
            elif criterion in {"perfect square", "perfect squares", "square", "squares"}:
                matched = n >= 0 and math.isqrt(n) ** 2 == n
            elif divisor:
                d = int(divisor[2])
                matched = (n > 0 and d % n == 0) if divisor[1].startswith("factor") else n % d == 0
            else:
                return None
        if matched:
            matches.append(chr(65 + index))
    return matches if matches and (plural or len(matches) == 1) else None


def solve_math(prompt: str, choices: list[str]) -> list[str] | None:
    """Return exact matching letters in option order or a written answer, else abstain."""
    try:
        if len(choices) > 26:
            return None
        text = _normalize(prompt)
        options = [re.sub(rf"^{chr(97+i)}[.)]\s+", "", _normalize(raw))
                   for i, raw in enumerate(choices)]
        points = re.fullmatch(
            rf".{{1,140}} (?:rose|grew|fell|increased|decreased) from ({_NUMBER})% to ({_NUMBER})%[.?] "
            r"how many percentage points did it (gain|lose|drop|rise|increase|decrease)\?",text)
        if points:
            start,end=F(points[1]),F(points[2])
            delta=end-start if points[3] in ("gain","rise","increase") else start-end
            if min(start,end,delta)<0 or max(start,end)>100:
                return None
            if not options:
                return [_render(delta)]
            chosen=[chr(65+i) for i,c in enumerate(options) if _literal(c)==delta]
            return chosen if len(chosen)==1 else None
        change = re.fullmatch(r"(?:an? |the )?[a-z ]+ (?:rises|falls|changes|increases|decreases) "
                              rf"from ({_NUMBER}) to ({_NUMBER})\. what is the percent(?:age)? "
                              r"(increase|decrease)\?", text)
        if change:
            text = f"percent {change[3]} from {change[1]} to {change[2]}"
        expr = re.fullmatch(rf"which expression (?:equals|is equal to) ({_SIGNED}) when x\s*=\s*({_SIGNED})\?", text)
        if expr and options:
            goal, x = map(F,expr.groups())
            matched = []
            for i,option in enumerate(options):
                if re.search(r"/\s*[0-9.]+\s*x",option):
                    return None
                slope, intercept = _Parser(re.sub(r"(?<=[0-9])\s*x", "*x", option)).parse()
                correct = slope*x+intercept==goal
                if correct!=(_substitute(option,x)==goal):
                    return None
                if correct:
                    matched.append(chr(65+i))
            return matched if len(matched)==1 else None
        if options and text.startswith(("which ", "choose ", "select ", "identify ")):
            return _property_choices(text.rstrip("?. "), options)
        value, mode = _calculate(text)
        if not choices:
            if mode == "bool":
                return [str(value)]
            return [_render(_bounded(value) * 100) + "%" if mode == "percent"
                    else _render(_bounded(value))]
        matches = []
        for i, choice in enumerate(options):
            letter = chr(65 + i)
            if mode == "bool":
                if choice not in {"true", "false", "yes", "no"}:
                    return None
                matched = value == (choice in {"true", "yes"})
            else:
                if mode == "x":
                    choice = re.sub(r"^x\s*=\s*", "", choice)
                numeric = _literal(choice)
                if numeric is None:
                    return None
                if mode == "percent" and not choice.endswith("%"):
                    numeric /= 100
                matched = numeric == value and (mode != "decimal" or not re.search(r"[/ %]", choice))
            if matched:
                matches.append(letter)
        return matches if len(matches) == 1 else None
    except (ValueError, ArithmeticError, TypeError, SyntaxError, RecursionError):
        return None


def _substitute(source: str, x: F | None) -> F:
    """Walk a restricted syntax tree numerically. No eval, compilation or names except x."""
    source = source.strip().replace("^", "**")
    if not re.fullmatch(r"[0-9x.+*/() -]+", source) or len(_TOKEN.findall(source)) > 96:
        raise ValueError("Invalid syntax or too many tokens")
    if re.search(r"/\s*[0-9.]+\s*x", source):
        raise ValueError("Ambiguous implied product in denominator")
    source = re.sub(r"(?<=[0-9])\s*x", "*x", source)
    tree = ast.parse(source, mode="eval")

    def visit(node: ast.AST) -> tuple[F, bool]:
        if isinstance(node, ast.Constant):
            raw = source[node.col_offset:node.end_col_offset]
            if not re.fullmatch(_NUMBER, raw):
                raise ValueError("Invalid literal")
            return _bounded(F(raw)), False
        if isinstance(node, ast.Name) and node.id == "x" and x is not None:
            return x, True
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value, has_x = visit(node.operand)
            return (-value if isinstance(node.op, ast.USub) else value), has_x
        if not isinstance(node, ast.BinOp):
            raise ValueError("Invalid expression")
        a, left_x = visit(node.left)
        b, right_x = visit(node.right)
        if isinstance(node.op, ast.Add):
            value = a + b
        elif isinstance(node.op, ast.Sub):
            value = a - b
        elif isinstance(node.op, ast.Mult) and not (left_x and right_x):
            value = a * b
        elif isinstance(node.op, ast.Div) and not right_x:
            value = a / b
        elif isinstance(node.op, ast.Pow) and not (left_x or right_x):
            if b.denominator != 1 or abs(b) > 32 or a == b == 0:
                raise ValueError("Unsupported exponent")
            value = a ** int(b)
        else:
            raise ValueError("Unsupported or nonlinear operation")
        return _bounded(value), left_x or right_x

    return visit(tree.body)[0]


def verify_independently(prompt: str, answer: str) -> bool:
    """Verify a proposed written number or option text, never a choice letter.

    Substitute into a linear equation and rule out identities with a second input.
    Use an independent syntax tree for arithmetic. Unsupported forms return False.
    """
    try:
        text, tf = _statement(_normalize(prompt))
        proposed = _normalize(answer)
        if tf:
            return False
        if "x" in text and text.count("=") == 1:
            candidate = _literal(re.sub(r"^x\s*=\s*", "", proposed))
            if candidate is None:
                return False
            left, right = text.split("=")
            return (_substitute(left, candidate) == _substitute(right, candidate)
                    and _substitute(left, candidate + 1) != _substitute(right, candidate + 1))
        candidate = _literal(proposed)
        if candidate is None:
            return False
        decimal = _DECIMAL.fullmatch(text)
        if decimal:
            if not re.fullmatch(_SIGNED, proposed):
                return False
            text = decimal[1]
            if text.endswith("%"):
                text = text[:-1] + "/100"
        percent = re.fullmatch(rf"({_SIGNED})\s*(?:%|percent) of ({_SIGNED})", text)
        if percent:
            text = f"({percent[2]}) * ({percent[1]}) / 100"
        if not decimal and re.fullmatch(_SIGNED, text):
            return False
        return _substitute(text, None) == candidate
    except (ValueError, ArithmeticError, SyntaxError, TypeError, RecursionError):
        return False
