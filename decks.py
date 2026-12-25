"""Quizzes. Bundled samples are read-only. Imported and typed questions live in the user's folder."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re

from backend import HOME, save_json

SAMPLES = Path(__file__).with_name("samples")
DECKS = HOME / "decks"
COURSE = HOME / "practice" / "E-Business-320.json"
LIMIT = 5 * 1024 * 1024


class DeckError(ValueError):
    """A problem the user can fix, worded for display."""


def clean(row, number=1):
    """Validate one question. Two to four choices. Source, page and excerpt are optional."""
    def fail(text):
        raise DeckError(f"Question {number}: {text}")
    if not isinstance(row, dict):
        fail("expected a set of named fields.")
    prompt, choices = row.get("prompt"), row.get("choices")
    if not isinstance(prompt, str) or not prompt.strip():
        fail("the question text is missing.")
    if not isinstance(choices, list) or not all(isinstance(c, str) and c.strip() for c in choices):
        fail("every choice needs text.")
    choices = [c.strip() for c in choices]
    if not 2 <= len(choices) <= 4:
        fail("add two to four choices.")
    if len({c.casefold() for c in choices}) != len(choices):
        fail("two choices are the same.")
    key = str(row.get("key") or "").strip().upper()
    if key not in tuple("ABCD"[:len(choices)]):
        fail(f"the answer must be a letter from A to {'ABCD'[len(choices) - 1]}.")
    item = {"file": str(row.get("file") or "").strip() or "General", "prompt": prompt.strip(),
            "choices": choices, "key": key}
    page = row.get("page")
    if page not in (None, ""):
        try:
            item["page"] = int(str(page))
        except ValueError:
            fail("the page must be a whole number.")
        if item["page"] < 1:
            fail("the page must be 1 or higher.")
    excerpt = row.get("excerpt")
    if isinstance(excerpt, str) and excerpt.strip():
        item["excerpt"] = excerpt.strip()[:1300]
    return item


def from_csv(text):
    """Spreadsheet layout: question, a, b, c, d, answer, then optional source, page and excerpt."""
    # Excel uses semicolons in some regions.
    delimiter = ";" if text.split("\n", 1)[0].count(";") >= 5 else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    reader.fieldnames = [(name or "").strip().lower() for name in reader.fieldnames or []]
    missing = {"question", "a", "b", "answer"} - set(reader.fieldnames)
    if missing:
        raise DeckError("The first row needs these columns: question, a, b, c, d, answer.")
    rows = []
    for number, row in enumerate(reader, 1):
        cells = {k: (v or "").strip() for k, v in row.items() if isinstance(k, str) and not isinstance(v, list)}
        if not any(cells.values()):
            continue
        choices = [cells.get(k, "") for k in "abcd"]
        while choices and not choices[-1]:
            choices.pop()
        rows.append(clean({"prompt": cells["question"], "choices": choices, "key": cells["answer"],
                           "file": cells.get("source"), "page": cells.get("page"),
                           "excerpt": cells.get("excerpt")}, number))
    return rows


def read(path):
    path = Path(path)
    try:
        if path.stat().st_size > LIMIT:
            raise DeckError("That file is larger than 5 MB.")
        raw = path.read_bytes()
    except OSError:
        raise DeckError("That file could not be opened.") from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    if path.suffix.lower() == ".csv":
        try:
            rows = from_csv(text)
        except csv.Error:
            raise DeckError("That CSV file could not be read.") from None
    else:
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            raise DeckError("That JSON file is not valid.") from None
        if not isinstance(data, list):
            raise DeckError("The JSON file must contain a list of questions.")
        rows = [clean(row, n) for n, row in enumerate(data, 1)]
    if not rows:
        raise DeckError("That file has no questions.")
    return rows


def available(samples=SAMPLES, folder=DECKS, course=COURSE):
    """Display name to path. The user's own quizzes come first."""
    found = {p.stem: p for p in sorted(Path(folder).glob("*.json"), key=lambda p: p.stem.casefold())}
    if Path(course).is_file():
        found.setdefault("E-Business", Path(course))
    for path in sorted(Path(samples).glob("*.json")):
        found.setdefault(path.stem + " (sample)", path)
    return found


def _target(name, folder):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)
    name = " ".join(name.split()).strip(". ")[:60].strip(". ")
    if not name or re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name.split(".")[0].strip()):
        raise DeckError("Give the quiz a different name.")
    return Path(folder) / (name + ".json")


def import_file(path, folder=DECKS):
    """Copy a checked quiz into the user's folder. Never overwrite another quiz."""
    rows = read(path)
    base = _target(Path(path).stem, folder)
    target, n = base, 2
    while target.exists():
        target = base.with_name(f"{base.stem} {n}.json")
        n += 1
    save_json(target, rows)
    return target.stem, len(rows)


def add_question(name, row, folder=DECKS):
    """Append to a quiz the user owns, creating it when needed."""
    target = _target(name, folder)
    rows = read(target) if target.exists() else []
    item = clean(row, len(rows) + 1)
    if any(r["prompt"].casefold() == item["prompt"].casefold() for r in rows):
        raise DeckError("That question is already in this quiz.")
    save_json(target, [*rows, item])
    return target.stem, len(rows) + 1
