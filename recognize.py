"""Text and control reconciliation. Receives only RGB pixels, never the answer key."""
from __future__ import annotations
from dataclasses import dataclass, field
import hashlib
import re
from string import ascii_uppercase
from screen import Line, norm

FORMATS = {
    "chooseone":"single", "chooseoneanswer":"single", "selectone":"single",
    "multiplechoice":"single", "singlechoice":"single", "selectoneanswer":"single",
    "selectall":"multi", "chooseall":"multi", "multipleselection":"multi",
    "selectallthatapply":"multi", "checkallthatapply":"multi",
    "trueorfalse":"tf", "true/false":"tf", "truefalse":"tf",
    "calculate":"math", "numericanswer":"math", "math":"math",
    "writtenanswer":"written", "shortanswer":"written", "freeresponse":"written",
}


@dataclass
class Question:
    number: int
    total: int
    kind: str
    prompt: str
    choices: list[str]
    visual: bool
    targets: dict[str,Line]
    field: Line | None
    next: Line
    skip: Line | None
    crop: tuple
    verified: bool = False
    passes: int = 1
    metadata: dict = field(default_factory=dict)

    def transcript(self):
        return tuple(norm(i) for i in [self.kind, self.prompt, *self.choices])

    def identity(self, frame):
        # A shuffled answer order is still the same text question.
        h = hashlib.sha256(repr((self.kind,norm(self.prompt),sorted(norm(c) for c in self.choices))).encode())
        if self.visual:
            h.update(frame.crop(self.crop).resize((80,64)).tobytes())
        return h.hexdigest()

    def matches(self, other):
        if ((self.number,self.total,self.visual,self.transcript()) !=
            (other.number,other.total,other.visual,other.transcript())):
            return False
        for a,b in zip([self.field, self.skip, self.next, *self.targets.values()],
                       [other.field, other.skip, other.next, *other.targets.values()]):
            if (a is None) != (b is None):
                return False
            if a and any(abs(x-y)>10 for x,y in zip(a.center(), b.center())):
                return False
        return True


class Unreadable(ValueError):
    pass


def parse(lines, words):
    if any(norm(l.text) in {"examcomplete","quizcomplete","testcomplete"} for l in lines[:2]):
        return None
    if any(re.search(r"\b(?:proctor(?:ed|ing)?|sign in|enter (?:your )?password|captcha|"
                     r"authentication required|monitoring (?:enabled|active))\b",l.text,re.I)
           or norm(l.text) in {"password","authentication","monitoring"} for l in lines):
        raise RuntimeError("Restricted or login screen. Automation stopped.")
    header = [(i, re.fullmatch(r"(?:question|item|q)\s*(\d+)\s*(?:of|/)\s*(\d+)",l.text,re.I))
              for i,l in enumerate(lines[:4])]
    headers = [(i,m) for i,m in header if m]
    if len(headers) != 1:
        raise Unreadable("Cannot confirm question number.")
    start, m = headers[0]
    number,total = map(int,m.groups())
    if not 1 <= number <= total <= 500:
        raise Unreadable("Ambiguous item number.")
    body = lines[start+1:]
    if len(body) < 4:
        raise Unreadable("Incomplete page.")
    kind = FORMATS.get(norm(body[0].text).strip(".:"))
    if not kind:
        raise Unreadable("Unrecognized question format.")
    prompt_lines = [body[1]]
    suffix = body[2:]
    while suffix and suffix[0].y - prompt_lines[-1].y < 48:
        prompt_lines.append(suffix.pop(0))
    first = prompt_lines[0]
    prompt = " ".join(l.text for l in prompt_lines)
    nexts = [w for w in words if norm(w.text) in {"next","continue"} and w.y >= lines[-1].y-15]
    skips = [w for w in words if norm(w.text) in {"skip","pass"} and w.y >= lines[-1].y-15]
    if len(nexts) != 1 or len(skips) > 1:
        raise Unreadable("Missing or ambiguous navigation.")
    nxt, skip = nexts[0], skips[0] if skips else None
    if nxt.y < lines[-1].y-18:
        raise Unreadable("Unexpected footer.")
    content = [l for l in suffix if l.y < nxt.y-16]
    if not content:
        raise Unreadable("No answer controls.")
    field = None
    targets = {}
    choices = []
    if kind in ("written","math"):
        field = content[-1]
        if norm(field.text).strip(".") not in {"typeyouranswer","enteranswer","youranswer","typehere","enteryouranswer","answerhere"}:
            raise Unreadable("Unable to verify a blank answer field.")
        top = field.y
    else:
        controls = []
        for l in reversed(content):
            label = re.sub(r"^[Cc]c([.),])", r"C\1", l.text)
            a = re.match(r"^\(?([A-Ha-h])(?:[.),:\-]\s*|\s+)(.+)$", label)
            if not a or (controls and controls[-1][0].y-l.y > 150):
                break
            controls.append((l,a[1].upper(),a[2]))
            if a[1].upper() == "A":
                break
        controls.reverse()
        if len(controls)<2 or (kind=="tf" and len(controls)!=2):
            raise Unreadable("Unreadable option labels.")
        for i,(row,letter,choice) in enumerate(controls):
            if letter != ascii_uppercase[i]:
                raise Unreadable("Choice sequence incomplete.")
            targets[letter] = row
            choice = re.sub(r"\b(should|can|could|would|may|must|do|did) \| (?=[a-z])",r"\1 I ",choice,flags=re.I)
            choices.append("C" if choice=="Cc" else choice)
        if nxt.y - controls[-1][0].y > 180:
            raise Unreadable("Possible missing last option.")
        top = controls[0][0].y
    visual = top - prompt_lines[-1].y > 128
    return Question(number,total,kind,prompt,choices,visual,targets,field,nxt,skip,
                    (25,body[0].y-12,975, nxt.y-38))


def combine(ocr, im, native, scale, threshold):
    rows, words = native
    if len(rows) < 3:
        return native
    nav = [w for w in words if norm(w.text) in {"next","continue","skip","pass"} and w.y>rows[1].bottom]
    if not nav:
        return native
    last = max(w.y for w in nav)
    cut = rows[1].bottom + 4
    printed,_ = ocr.printed(im.crop((0,0,im.width,last-18)),scale,threshold)
    content = [r for r in printed if cut < r.y < last-18]
    return [*rows[:2],*content,rows[-1]],words


def recognize(ocr, im):
    scans = []
    errors = []
    ends = 0
    native = ocr.read(im,1)
    for count,scale in enumerate((1,1.5,1.25,2,1.55,1.8),1):
        try:
            if count == 1:
                sample = native
            elif count in (2,3,6):
                sample = combine(ocr, im, native, scale, 115 if count==2 else 130)
            else:
                native = sample = ocr.read(im,scale)
            q = parse(*sample)
        except Unreadable as e:
            errors.append(str(e))
            continue
        if q is None:
            ends += 1
            if ends >= 2:
                return None
            continue
        q.passes = count
        matched=next((other for other in scans if q.matches(other)),None)
        if matched:
            # OCR occasionally fuses a leading article to the following word.
            # Preserve the space only when another agreeing reader saw it.
            def separate(a,b):
                return b if re.match(r"^[AI] [a-z]{2,}\b",b) and a.startswith(b[0]+b[2:].split()[0]) else a
            q.choices=[separate(x,y) for x,y in zip(q.choices,matched.choices)]
            q.prompt=separate(q.prompt,matched.prompt)
            q.verified = True
            return q
        scans.append(q)
    # A stable control layout permits skipping even if some words disagree.
    if len(scans) >= 2:
        a,b = scans[:2]
        if (a.number,a.total,a.kind)==(b.number,b.total,b.kind) and a.skip and b.skip and (
                max(abs(x-y) for x,y in zip(a.skip.center(), b.skip.center())) < 8):
            a.passes = 4
            return a
    raise Unreadable(errors[-1] if errors else "OCR readings disagree. No input sent.")
