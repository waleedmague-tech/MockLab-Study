"""Private single-session exam. Scoring and answer keys stay on the Python side."""
from __future__ import annotations

import base64
import html
import re
import secrets
import struct
import threading
import unicodedata
import zlib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

FORMATS = dict(single="Choose one", multi="Select all", tf="True or false",
               math="Calculate", written="Written answer")


@dataclass(frozen=True)
class Item:
    kind: str
    prompt: str
    choices: tuple[str, ...]
    key: tuple[str, ...]
    exhibit: str = ""
    aliases: tuple[str, ...] = ()


def one(prompt, options, key, exhibit=""):
    return Item("single", prompt, tuple(options.split("|")), (key,), exhibit)


def many(prompt, options, key, exhibit=""):
    return Item("multi", prompt, tuple(options.split("|")), tuple(key), exhibit)


def truth(prompt, key, exhibit=""):
    return Item("tf", prompt, ("True", "False"), ("A" if key else "B",), exhibit)


def calc(prompt, key, exhibit=""):
    return Item("math", prompt, (), (str(key),), exhibit)


def word(prompt, key, *aliases, exhibit=""):
    return Item("written", prompt, (), (key,), exhibit, aliases)


def table(headers, rows):
    def row(cells, tag):
        return "<tr>" + "".join(f"<{tag}>{html.escape(str(cell))}</{tag}>" for cell in cells) + "</tr>"
    return "<table>" + row(headers, "th") + "".join(row(x, "td") for x in rows) + "</table>"


def diagram(content):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 176" width="480" '
            'height="176" font-family="Arial" font-size="25" fill="#14283b">'
            + content + "</svg>")


def bars(labels, values):
    return diagram("".join(
        f'<rect x="{32+116*i}" y="{131-v}" width="72" height="{v}" rx="4" fill="#076e79"/>'
        f'<text x="{68+116*i}" y="164" text-anchor="middle">{label}</text>'
        for i, (label, v) in enumerate(zip(labels, values))
    ))


def tiles(pattern):
    """Generate a real RGB PNG, with no alternate text describing its contents."""
    palette = {"R": b"\xde\x39\x38", "B": b"\x29\x64\xd1", "G": b"\x12\x99\x48",
               "Y": b"\xf4\xc2\x09", ".": b"\xff\xff\xff"}
    lines = pattern.split("/")
    height, width = len(lines) * 80, len(lines[0]) * 80
    pixels = bytearray()
    for line in lines:
        for y in range(80):
            pixels.append(0)
            for color in line:
                for x in range(80):
                    pixels += palette[color if (x-40)**2 + (y-40)**2 < 31**2 else "."]

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind+data)))

    raw = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(pixels))) + chunk(b"IEND", b""))
    return '<img alt="" src="data:image/png;base64,' + base64.b64encode(raw).decode() + '">'


_rectangle = diagram('<rect x="104" y="18" width="248" height="110" fill="#d5edec" '
                     'stroke="#08696f" stroke-width="4"/>'
                     '<text x="220" y="161">9</text><text x="369" y="82">4</text>')
_triangle = diagram('<path d="M130 18 V134 H353 Z" fill="#d5edec" stroke="#08696f" '
                    'stroke-width="4"/><path d="M130 117 H147 V134" stroke="#08696f" '
                    'stroke-width="3" fill="none"/>'
                    '<text x="230" y="164">8</text><text x="97" y="87">6</text>')


# Ordered by item number. No answer indicators, answer keys or grades in the HTML.
QUESTIONS = (
    # 1–10
    one("Which planet is closest to the Sun?", "Mars|Mercury|Venus|Earth", "B"),
    calc("Calculate 47 + 38", 85),
    many("Which of these numbers are prime?", "13|21|29|39", "AC"),
    truth("A square has exactly four lines of symmetry.", True),
    word("What is the capital of Japan?", "Tokyo", "Tōkyō"),
    one("Which team has the tallest bar?", "Red|Blue|Gold|Mint", "C",
        bars(["Red", "Blue", "Gold", "Mint"], [55, 73, 122, 35])),
    calc("Calculate (14 + 6) * 3", 60),
    one("Which word is a verb?", "Silently|Bright|Happiness|Swim", "D"),
    truth("The chemical symbol for silver is Si.", False),
    many("Which colors appear in the image?", "Red|Green|Yellow|Blue", "ABD", tiles("RBGB/GGRB")),
    # 11–20
    word("Which gas makes up most of Earth's atmosphere?", "nitrogen", "N2", "nitrogen gas"),
    calc("Calculate 144 / 12", 12),
    one("Who wrote the novel Pride and Prejudice?", "Jane Austen|George Eliot|Virginia Woolf|Mary Shelley", "A"),
    many("Which animals are mammals?", "Shark|Dolphin|Bat|Penguin", "BC"),
    truth("Every multiple of six is also a multiple of three.", True),
    one("Which day had the fewest visitors?", "Monday|Tuesday|Wednesday|Thursday", "D",
        table(["Monday", "Tuesday", "Wednesday", "Thursday"], [[43, 29, 58, 16]])),
    calc("What is 15 percent of 240?", 36),
    word("Give the chemical symbol for gold.", "Au"),
    one("Which fraction is largest?", "3/8|5/12|7/16|2/5", "C"),
    truth("The Atlantic Ocean is larger than the Pacific Ocean.", False),
    # 21–30
    calc("Calculate 97 - 168", -71),
    many("Which countries border Germany?", "Poland|France|Spain|Austria", "ABD"),
    one("What is the area of the rectangle?", "26|36|18|13", "B", _rectangle),
    word("Name the process by which plants use light to make sugars.", "photosynthesis"),
    truth("An octagon has seven sides.", False),
    one("Which data structure uses first in, first out?", "Stack|Queue|Tree|Set", "B"),
    calc("Calculate 2.5 * 14", 35),
    many("Which are renewable energy sources?", "Coal|Wind|Natural gas|Sunlight", "BD"),
    one("How many red dots are shown?", "2|3|4|5", "B", tiles("BRGR/RBYG")),
    truth("Sound can travel through a perfect vacuum.", False),
    # 31–40
    word("Which organ pumps blood through the human body?", "heart", "the heart"),
    one("What is the next term in 4, 9, 16, 25, 36, ...?", "42|47|49|64", "C"),
    calc("Calculate 81 / 9 + 7 * 3", 30),
    many("Which words are plural nouns?", "Children|Mouse|Geese|Cities", "ACD"),
    truth("The blue bar is taller than the gold bar.", True,
          bars(["Blue", "Gold", "Pink", "Gray"], [111, 42, 58, 88])),
    one("Which element has atomic number 6?", "Carbon|Oxygen|Boron|Helium", "A"),
    word("What is the opposite of north?", "south", "S"),
    calc("Solve for x: 3x + 5 = 26", 7),
    one("Which pair of values has a sum of 50?", "A and B|B and C|A and D|C and D", "D",
        table(["A", "B", "C", "D"], [[16, 25, 31, 19]])),
    truth("All rectangles have four equal sides.", False),
    # 41–50
    many("Which numbers are divisible by both 2 and 5?", "20|25|38|70", "AD"),
    calc("Calculate 7 * (32 - 19)", 91),
    one("What is the unit of electrical resistance?", "Volt|Watt|Ampere|Ohm", "D"),
    word("Name the largest planet in our solar system.", "Jupiter"),
    truth("Binary 1010 represents decimal ten.", True),
    one("Which color is in the top right corner?", "Yellow|Blue|Green|Red", "A", tiles("BRGY/YGBR")),
    calc("A box holds 8 pens. How many pens are in 17 boxes?", 136),
    many("Which are programming languages?", "Python|JPEG|Rust|Java", "ACD"),
    one("Which country contains the city of Kyoto?", "China|Japan|Thailand|India", "B"),
    truth("An equilateral triangle has three equal angles.", True),
    # 51–60
    word("What is the past tense of the verb go?", "went"),
    calc("Calculate 5 * 5 * 5 - 25", 100),
    one("What is the length of the hypotenuse?", "10|12|14|16", "A", _triangle),
    many("Which numbers are perfect squares?", "27|36|49|64", "BCD"),
    truth("Water freezes at 100 degrees Celsius at sea level.", False),
    one("What is the probability of rolling a 6 on a fair six-sided die?", "1/2|1/3|1/4|1/6", "D"),
    word("What is the largest ocean on Earth?", "Pacific", "Pacific Ocean", "the Pacific", "the Pacific Ocean"),
    calc("Calculate 84 / 16", "5.25"),
    many("Which months had more than 40 sales?", "May|June|July|August", "AB",
         table(["May", "June", "July", "August"], [[63, 48, 40, 22]])),
    truth("The Moon produces its own visible sunlight.", False),
    # 61–70
    one("Which number is the median of 8, 2, 11, 6, 3?", "3|6|8|11", "B"),
    calc("Calculate 4.75 + 6.25", 11),
    word("What is the freezing point of water in Celsius? Give a number.", "0", "zero", "0°C", "0 °C"),
    many("Which planets have rings?", "Mars|Jupiter|Saturn|Venus", "BC"),
    truth("In a right triangle, the hypotenuse is the longest side.", True),
    one("Which bar is the shortest?", "A|B|C|D", "A", bars("ABCD", [27, 77, 116, 66])),
    calc("What is the mean of 12, 14, 17 and 21?", 16),
    one("Which word is closest in meaning to rapid?", "Gentle|Late|Swift|Heavy", "C"),
    many("Which units measure length?", "Meter|Liter|Mile|Gram", "AC"),
    truth("All the dots in this image are blue.", False, tiles("BBBB/BBGB")),
    # 71–80
    calc("Calculate 3/4 + 1/8 as a decimal.", "0.875"),
    one("A train travels 180 km in 3 hours. What is its speed in km/h?", "30|45|60|90", "C"),
    word("What is the capital of Canada?", "Ottawa"),
    many("Which are common states of matter?", "Liquid|Heat|Solid|Gas", "ACD"),
    truth("The sum of two odd integers is always even.", True),
    one("Which direction does the shape point?", "Up|Down|Left|Right", "D",
        diagram('<path fill="#2161b2" d="M90 61 H284 V12 L400 88 L284 164 V115 H90 Z"/>')),
    calc("Calculate 1000 - 27 * 23", 379),
    one("Which expression equals 16 when x = 3?", "5x + 1|3x + 6|2x + 9|4x - 1", "A"),
    word("What is the chemical formula of water?", "H2O", "H₂O"),
    many("Which fruits have a price below 5?", "Apple|Pear|Lime|Plum", "BD",
         table(["Apple", "Pear", "Lime", "Plum"], [[6, 4, 8, 3]])),
    # 81–90
    truth("The boiling point of water increases with pressure.", True),
    one("Which instrument measures atmospheric pressure?", "Thermometer|Barometer|Ammeter|Compass", "B"),
    calc("Calculate (9 - 15) * (7 - 3)", -24),
    many("Which words are spelled correctly?", "Receive|Accomodate|Separate|Definately", "AC"),
    word("Name the star at the center of our solar system.", "Sun", "the Sun", "Sol"),
    one("How many sides does the polygon have?", "4|5|6|8", "C",
        diagram('<polygon fill="#176969" points="151,88 198,9 282,9 329,88 282,167 198,167"/>')),
    calc("A price rises from 80 to 100. What is the percent increase?", 25),
    truth("A kilogram is equal to 100 grams.", False),
    one("Which is the smallest value?", "0.35|0.5|0.305|0.53", "C"),
    many("Which colors occur exactly twice?", "Red|Blue|Green|Yellow", "AC", tiles("RBRG/GBBY")),
    # 91–100
    word("Which force pulls objects toward Earth?", "gravity", "gravitational force", "gravitation"),
    calc("Calculate 18 * 12 / 9", 24),
    one("Which is a valid IPv4 address?", "10.1.0.256|192.168.1.5|1.2.3|172.16.400.1", "B"),
    many("Which values solve the equation x squared = 25?", "-25|-5|5|25", "BC"),
    truth("The green column has the highest value.", True,
          table(["Red", "Green", "Blue"], [[18, 55, 41]])),
    one("What is the greatest common divisor of 24 and 60?", "4|6|8|12", "D"),
    calc("Calculate 63 - (15 + 5) / 4", 58),
    word("What is the name of a polygon with five sides?", "pentagon", "a pentagon"),
    many("Which are examples of punctuation marks?", "Comma|Vowel|Period|Colon", "ACD"),
    one("What is the next number in 1, 1, 2, 3, 5, 8, 13, ...?", "18|19|20|21", "D"),
    # 101–112, separate model calibration set
    one("Which gas do plants absorb during photosynthesis?", "Hydrogen|Carbon dioxide|Helium|Oxygen", "B"),
    calc("Calculate 18 + 24 / 6", 22),
    many("Which numbers are even?", "11|14|23|32", "BD"),
    truth("All prime numbers are odd.", False),
    word("What is the capital of France?", "Paris"),
    one("Which animal has the highest count?", "Cat|Dog|Fox|Owl", "C",
        table(["Cat", "Dog", "Fox", "Owl"], [[19, 7, 35, 17]])),
    calc("Solve for x: 4x - 3 = 33", 9),
    many("Which colors are present?", "Red|Green|Blue|Yellow", "BC", tiles("BGBG/GGBB")),
    one("Which fraction is equivalent to 0.75?", "3/4|2/3|1/2|4/5", "A"),
    truth("The bar marked East is the tallest.", True,
          bars(["North", "West", "South", "East"], [70, 33, 59, 118])),
    word("What is the largest continent by area?", "Asia"),
    calc("A bag contains 5 red and 15 blue balls. What percent are red?", 25),
)


_CSS = """
* { box-sizing:border-box }
body { background:#eef3f6; color:#132537; font:24px/1.32 Arial,sans-serif; margin:0; padding:24px 3% }
main { --ink:#095e64; --pale:#ddf3f2; --line:#9fc7ca; max-width:912px;
       margin:0 auto; background:white; border:1px solid #d4dfe6; border-radius:22px;
       padding:28px 40px 32px; box-shadow:0 8px 18px #0e364309 }
header { font-size:24px; font-weight:600; color:#244256 }
.track { height:7px; margin:12px 0 25px; background:#e4edf0; border-radius:6px; overflow:hidden }
.track i { height:100%; display:block; background:var(--ink) }
.format { color:var(--ink); font-size:24px; margin:0 0 12px }
h1 { font-size:27px; font-weight:600; margin:0 }
figure { display:flex; margin:20px 0 0; min-height:158px; align-items:center;
         justify-content:center; overflow:auto }
table { border-collapse:collapse; font-size:25px; text-align:center }
th, td { border:2px solid var(--line); padding:14px 22px }
th { color:#173e50; background:var(--pale) }
.answers { display:grid; gap:12px; margin:26px 0 0 }
label, input, button { font:25px/1.28 Arial,sans-serif; color:#122536 }
label, input[type=text] { padding:12px 22px; background:#fbfcfe; border-radius:12px;
                         border:2px solid #bdcdd9; width:100%; position:relative }
label { display:flex; gap:16px; cursor:pointer }
label input { opacity:0; width:1px; height:1px; position:absolute }
label:has(:checked) { background:var(--pale); border-color:var(--ink); box-shadow:inset 7px 0 var(--ink) }
label:has(:focus-visible), button:focus-visible, input[type=text]:focus { outline:3px solid var(--ink) }
input::placeholder { color:#445668; opacity:1 }
footer { display:flex; justify-content:space-between; border-top:2px solid #e6edf2;
         padding-top:20px; margin-top:26px }
button { min-width:142px; border:2px solid #b9cbd6; border-radius:12px; background:#fff;
         cursor:pointer; font-weight:600; padding:10px 24px }
button[value=next] { background:var(--pale); color:#122537; border-color:var(--ink) }
.paper { --ink:#49318c; --pale:#eee9ff; --line:#c6bbe4; border-top:8px solid var(--ink);
         padding-inline:54px; border-radius:8px; max-width:884px }
.paper label { border-radius:6px; padding-block:16px }
.paper footer { justify-content:flex-end; gap:20px }
.wide { --ink:#164e8f; --pale:#e5f0ff; --line:#b3cbdf; max-width:960px; border-left:10px solid var(--ink) }
.wide .answers { margin-left:30px; gap:9px }
.wide header, .wide .format, .wide h1 { text-align:center }
.wide label { padding-block:10px }
.tall { margin-top:52px; padding-block:42px }
.tall .answers { gap:23px }
.tall label { padding-block:28px }
.tall footer { margin-top:40px; padding-top:33px }
"""


def _render(index, total, item, nonce, layout):
    page = ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>MockLab Practice</title><style>{_CSS}</style><body>')
    if item is None:
        return page + '<main><h1>Exam complete</h1></main></body></html>'
    style = ("base", "paper", "wide")[layout % 3]
    if layout % 7 == 6 or layout % 17 == 10:
        style += " tall"
    page += f"""<main class="{style}">
        <header>Question {index+1} of {total}</header>
        <div class="track"><i style="width:{(index+1)*100/total:.2f}%"></i></div>
        <p class="format">{FORMATS[item.kind]}</p>
        <h1>{html.escape(item.prompt)}</h1>"""
    if item.exhibit:
        page += f"<figure>{item.exhibit}</figure>"
    page += ('<form method="post" autocomplete="off">'
             f'<input type="hidden" name="step" value="{nonce}"><div class="answers">')
    if item.choices:
        kind = "checkbox" if item.kind == "multi" else "radio"
        for letter, label in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", item.choices):
            page += (f'<label><input type="{kind}" name="answer" value="{letter}">'
                     f'<span>{letter}.</span><span>{html.escape(label)}</span></label>')
    else:
        page += ('<input type="text" placeholder="Type your answer" aria-label="Type your answer" '
                 'maxlength="1024" name="answer" spellcheck="false">')
    return page + """</div><footer>
        <button type="submit" name="action" value="skip">Skip</button>
        <button type="submit" name="action" value="next">Next</button>
        </footer></form></main></body></html>"""


def _normalize(value):
    text = unicodedata.normalize("NFKC", value).strip().casefold().rstrip(".")
    return " ".join(text.split())


def _grade(item, given):
    if not given:
        return False
    if item.choices:
        return tuple(given) == item.key
    value = _normalize(given[0])
    if item.kind == "math":
        value = value.replace("−", "-")
        if "percent" in item.prompt.lower() and value.endswith("%"):
            value = value[:-1].strip()
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", value):
            return False
        try:
            return Decimal(value) == Decimal(item.key[0])
        except InvalidOperation:
            return False
    return any(value == _normalize(key) for key in item.key + item.aliases)


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status=200, body=""):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src data:; "
                         "style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        self.send_header("Referrer-Policy", "same-origin")
        if status == 303:
            self.send_header("Location", self.server.exam._path)
        self.end_headers()
        if data:
            self.wfile.write(data)

    def _valid(self):
        exam = self.server.exam
        return self.path == exam._path and self.headers.get("Host") == exam._host

    def do_GET(self):
        if not self._valid():
            return self._send(404)
        self._send(body=self.server.exam._page())

    def do_POST(self):
        exam = self.server.exam
        if not self._valid() or self.headers.get("Origin") != "http://" + exam._host:
            return self._send(403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                return self._send(400)
            values = parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=10,
                              strict_parsing=True, errors="strict")
        except (ValueError, OSError):
            return self._send(400)
        self._send(303 if exam._submit(values) else 409)


class Exam:
    """One fresh loopback server per run, with an unguessable URL and single-use steps."""

    def __init__(self, limit=100, offset=0, *, bank=QUESTIONS):
        if not (0 <= offset < len(bank) and 1 <= limit <= len(bank) - offset):
            raise ValueError("Invalid question range")
        self._bank = bank
        self.offset = offset
        self.limit = limit
        self._lock = threading.Lock()
        self._records = []
        self._path = "/practice/" + secrets.token_urlsafe(24)
        self._nonce = secrets.token_urlsafe(18)

    def __enter__(self):
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self._server.exam = self
        self._host = f"127.0.0.1:{self._server.server_port}"
        self.url = f"http://{self._host}{self._path}"
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.1,), daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *args):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()

    def _page(self):
        with self._lock:
            pos = len(self._records)
            index = self.offset + pos
            item = self._bank[index] if pos < self.limit else None
            return _render(pos, self.limit, item, self._nonce, index)

    def _submit(self, values):
        with self._lock:
            pos = len(self._records)
            if pos >= self.limit or values.get("step") != [self._nonce]:
                return False
            index = self.offset + pos
            item = self._bank[index]
            skip = values.get("action") == ["skip"]
            given = [] if skip else [v.strip() for v in values.get("answer", []) if v.strip()]
            if not skip:
                if values.get("action") != ["next"] or not given or len(given) != len(set(given)):
                    return False
                if item.kind != "multi" and len(given) != 1:
                    return False
                if item.choices:
                    if not set(given) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ"[:len(item.choices)]):
                        return False
                    given.sort()
                elif len(given[0]) > 1024:
                    return False
            self._records.append({
                "id": index+1, "prompt": item.prompt, "choices": list(item.choices),
                "kind": item.kind, "expected": list(item.key), "actual": given,
                "correct": _grade(item, given), "skipped": skip, "visual": bool(item.exhibit),
            })
            self._nonce = secrets.token_urlsafe(18)
            return True

    def results(self):
        with self._lock:
            return [{k: v.copy() if isinstance(v, list) else v for k, v in row.items()}
                    for row in self._records]


if __name__ == "__main__":
    with Exam() as exam:
        print("Private practice URL for this session", exam.url)
        input("Press Enter to stop the local server.\n")
        results = exam.results()
        print(sum(r["correct"] for r in results), "correct out of", len(results), "processed")
