"""Build one offline, printable report from a saved MockLab session."""
from __future__ import annotations

import base64
from collections import Counter
from datetime import datetime
from hashlib import sha256
from html import escape
import json
from pathlib import Path


_MODES = {"demo": "Quick test", "calibrate": "Model calibration", "benchmark": "Benchmark", "course": "Course assessment",
          "unseen": "Challenge set","review":"Course retest · selected items only",
          "mixed":"Mixed chapters · sample"}
_KINDS = {"single": "Single choice", "multi": "Multiple selection", "tf": "True or false",
          "math": "Mathematics", "written": "Written answer"}
_STATES = {"complete", "stopped", "running", "interrupted", "missing submissions"}
_DASH = "—"


def _e(value):
    return escape(str(value if value is not None else _DASH))


def _num(value, unit="", places=0):
    if type(value) not in (int, float):
        return _DASH
    return f"{value:,.{places}f}{unit}"


def _seconds(value):
    return _num(value, " s", 2)


def _pct(n, total):
    return (f"{n*100/total:.2f}".rstrip("0").rstrip(".") + "%") if total else _DASH


def _metric(label, value, note):
    return f'<div><span>{_e(label)}</span><b>{_e(value)}</b><small>{_e(note)}</small></div>'


def _facts(pairs):
    return '<dl>' + ''.join(f"<dt>{_e(label)}</dt><dd>{_e(value)}</dd>"
                           for label, value in pairs) + '</dl>'


def _format_counts(summary):
    parts = []
    for code, counts in summary.get("formats", {}).items():
        parts.append((_KINDS.get(code, code), counts["correct"], counts["n"]))
    if summary.get("visuals"):
        parts.append(("With a visual", summary["visual_correct"], summary["visuals"]))
    if not parts:
        return "<p>No graded questions yet.</p>"
    bars = ""
    for title, n, total in parts:
        bars += (f'<div class="bar"><span>{_e(title)}</span>'
                 f'<progress aria-label="{_e(title)}" max="{_e(total)}" value="{_e(n)}"></progress>'
                 f'<span>{_e(n)} / {_e(total)}</span><strong>{_pct(n, total)}</strong></div>')
    if summary.get("visuals"):
        bars += "<small>Visual questions also count toward their answer formats.</small>"
    return bars


def _resources(report):
    info, loaded = report.get("resources", {}), report.get("loaded", {})
    if not info and not loaded:
        return ""
    hw = info.get("hardware_at_start", {})
    html = '<details class="card machine"><summary>Hardware and resource use</summary>'
    if hw:
        html += _facts([("Processor", hw.get("cpu")),
                        ("Physical / logical cores", f'{_num(hw.get("cores"))} / {_num(hw.get("logical_cpus"))}'),
                        ("RAM, total / available", f'{_num(hw.get("ram_mib"), " MiB")} / {_num(hw.get("ram_free_mib"), " MiB")}'),
                        ("Graphics", hw.get("gpu")), ("NVIDIA driver", hw.get("driver")),
                        ("VRAM, total / free", f'{_num(hw.get("vram_mib"), " MiB")} / {_num(hw.get("vram_free_mib"), " MiB")}'),
                        ("System", hw.get("os")), ("Python", hw.get("python"))])
        html += '<small>Available memory was measured when sampling started.</small>'
    if loaded:
        def mebibytes(key):
            value = loaded.get(key)
            return _num(value / 1048576, " MiB") if isinstance(value, (int, float)) else _DASH
        html += _facts([("Loaded model", loaded.get("name")), ("Context length", _num(loaded.get("context_length"))),
                        ("Model size", mebibytes("size")), ("Model in VRAM", mebibytes("size_vram"))])
    if info:
        html += ('<div class="scroll"><table><thead><tr><th>Measurement</th>'
                 '<th>Mean</th><th>Peak</th></tr></thead><tbody>')
        for name, key, unit in [
                ("App process tree · resident memory", "app_process_tree_rss_mib", " MiB"),
                ("System · CPU use", "system_cpu_percent", "%"),
                ("System · RAM used", "system_ram_mib", " MiB"),
                ("Device · GPU use", "device_gpu_percent", "%"),
                ("Device · VRAM used", "device_vram_mib", " MiB")]:
            html += (f'<tr><td>{name}</td><td>{_num(info.get("mean_"+key), unit, 1)}</td>'
                     f'<td>{_num(info.get("peak_"+key), unit, 1)}</td></tr>')
        html += (f'</tbody></table></div><small>{_num(info.get("samples"))} samples. '
                 'Resident memory sums the app and its child processes. Shared pages can count more than once. '
                 'System and device measurements include other programs. A dash indicates missing data.</small>')
    return html + '</details>'


def _overview(report, private):
    rows = report.get("items", [])
    summary = report.get("summary", {})
    submitted = sum(bool(row.get("submitted")) for row in rows)
    skips = len(rows) - submitted
    total = _num(report.get("planned"))
    if private:
        return ('<section class="metrics private">'
                + _metric("Processed", len(rows), "Recorded questions")
                + _metric("Submitted", submitted, "Answer sent")
                + _metric("Skipped", skips, "No answer sent") + '</section>'
                '<p class="note">This view shows only question numbers, submission status and elapsed time. '
                'Scores are unavailable for private practice.</p>')

    graded = [r for r in rows if "grade" in r]
    n = len(graded)
    sent = [r for r in graded if not r["grade"]["skipped"]]
    right = sum(bool(r["grade"]["correct"]) for r in graded)
    match = sum(bool(r.get("recognized")) for r in graded)
    reasons = Counter(row.get("decision") or "No decision" for row in rows if not row.get("submitted"))
    review = ""
    if reasons:
        reason_counts = " &nbsp; · &nbsp; ".join(f"{_e(reason)} ({count})" for reason, count in reasons.items())
        review = f'<p class="attention"><strong>Skipped for review</strong> &nbsp; {reason_counts}</p>'
    timing = _facts([("Total time", _seconds(summary.get("seconds"))),
                     ("Mean per question", _seconds(summary.get("mean_seconds"))),
                     ("Median", _seconds(summary.get("median_seconds"))),
                     ("95th percentile", _seconds(summary.get("p95_seconds"))),
                     ("Model calls", _num(summary.get("calls"))),
                     ("Generated tokens", _num(summary.get("tokens")))])
    return (
        '<section class="metrics">'
        + _metric("Overall accuracy", _pct(right, n), f"{right} correct / {n} graded, including skips")
        + _metric("Submitted accuracy", _pct(right, len(sent)), f"{right} correct / {len(sent)} graded answers")
        + _metric("Recognition", _pct(match, n), f"{match} matches / {n} graded")
        + _metric("Skipped", skips, f"{len(rows)} processed / {total} planned")
        + '</section>' + review + '<section class="pair"><article class="card"><h2>Accuracy by format</h2>'
        + _format_counts(summary) + '</article><article class="card"><h2>Time and inference</h2>'
        + timing + '</article></section>'
        '<p class="note"><strong>Recognition scoring.</strong> The question, ordered choices, format and '
        'presence of a visual must all match. The comparison ignores whitespace and case, normalizes Unicode, '
        'apostrophes and minus signs, and retains punctuation. Detection alone counts for a visual. '
        'The score does not measure transcription of its contents.</p>'
        + _resources(report))


def _answer(values):
    return ", ".join(map(str, values)) if values else _DASH


def _citation(name, number):
    unit = "slide" if name.lower().endswith(".pptx") else "page"
    return f"{name} · {unit} {number}"


def _course(report):
    if report.get("mode") not in {"course","review","mixed"}:
        return ""
    graded=[r for r in report["items"] if "reference" in r.get("grade",{})]
    n=len(graded)
    if not n:
        return ""
    files=sorted({r["grade"]["reference"][0] for r in graded})
    rows=[]
    for name in files:
        group=[r for r in graded if r["grade"]["reference"][0]==name]
        correct=sum(r["grade"]["correct"] for r in group)
        skips=sum(r["grade"]["skipped"] for r in group)
        first=sum(r.get("source_rank")==1 for r in group)
        best=sum(bool(r.get("source_rank")) for r in group)
        rows.append(f'<tr><td>{_e(name)}</td><td>{len(group)}</td><td>{correct}</td>'
                    f'<td>{len(group)-correct-skips}</td><td>{skips}</td><td>{_pct(correct,len(group))}</td>'
                    f'<td>{first}</td><td>{best}</td></tr>')
    used=sum(bool(r["verification"].get("evidence")) for r in graded)
    fallback=sum(bool(r["verification"].get("general_fallback")) for r in graded)
    same_page=sum(any([hit["file"],hit["page"]]==r["grade"]["reference"]
                      for hit in r["verification"].get("evidence",[])) for r in graded)
    titles=("Study file","Items","Correct","Wrong","Skipped","Accuracy","Top 1","Top 6")
    return ('<section class="card"><h2>Evidence by chapter</h2>'
            f'<p>{used} responses used source evidence. {fallback} questions reached the general knowledge fallback. '
            f'The model cited the assigned source page on {same_page} of {n} items.</p>'
            '<div class="scroll"><table><thead><tr>'+''.join(f'<th>{t}</th>' for t in titles)
            +'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
            '<small>Top 1 and Top 6 count retrievals containing the assigned page or slide. '
            'Another passage can also support a correct answer. The assigned page comes from the question writer '
            'and is compared after submission. A citation alone does not establish correctness.</small></section>')


def _source(title, row):
    choices = "".join(f"<li>{_e(option)}</li>" for option in row.get("choices", []))
    return (f'<div><strong>{title}</strong><p>{_e(row.get("prompt"))}</p>'
            + (f'<ol type="A">{choices}</ol>' if choices else '') + '</div>')


def _item_details(row, grade):
    metadata = row.get("verification", {})
    sources = _source("Read from screen", row)
    if grade:
        sources += _source("Original question", grade)
    pairs = [("Decision", row.get("decision")),
             ("Proposed answer", _answer(row.get("answer"))),
             ("Recorded answer", _answer(grade.get("actual"))),
             ("Answer key", _answer(grade.get("expected"))),
             ("OCR passes", _num(row.get("ocr_passes"))),
             ("OCR agreement", "Yes" if row.get("verified_ocr") else "No"),
             ("Visual detected", "Yes" if row.get("visual_detected") else "No")]
    if grade:
        pairs.extend([("Original format", _KINDS.get(grade["kind"], grade["kind"])),
                      ("Visual present", "Yes" if grade["visual"] else "No")])
    if metadata.get("vision_transcription"):
        pairs.append(("Vision transcription", "Requested"))
    if "python" in metadata:
        pairs.append(("Python result", _answer(metadata["python"])))
    if "pixel_counts" in metadata:
        pairs.append(("Pixel counts", ", ".join(f"{k} {v}" for k,v in metadata["pixel_counts"].items())))
    if "table" in metadata:
        pairs.append(("Table readings", ", ".join(f"{k} {v}" for k,v in metadata["table"].items())))
    if "numeric_grid" in metadata:
        pairs.append(("Table readings"," / ".join(" | ".join(row) for row in metadata["numeric_grid"])))
    if "clock" in metadata:
        pairs.append(("Clock measurement",metadata["clock"]))
    if "sequence_prediction" in metadata:
        pairs.append(("Sequence prediction", metadata["sequence_prediction"]))
    if metadata.get("cross_multiplication"):
        pairs.append(("Fraction cross-check", "Verified by cross multiplication"))
    if metadata.get("independent_calculation"):
        pairs.append(("Second calculation", "Agreed"))
    if metadata.get("calculation"):
        pairs.append(("Calculation",metadata["calculation"]))
    for i, result in enumerate(metadata.get("checks", []), 1):
        pairs.append((f"Model check {i}", _answer(result) if result else "Abstained"))
    pairs.extend([("Read time", _seconds(row.get("read_seconds"))),
                  ("Solve time", _seconds(row.get("solve_seconds")))])
    evidence=""
    if "reference" in grade:
        pairs.append(("Assigned source",_citation(*grade["reference"])))
        pairs.append(("Source rank",row.get("source_rank") or "Outside top six"))
        hits=metadata.get("retrieved",[])
        for i,v in enumerate(metadata.get("source_checks",[]),1):
            ref=v["source"]
            citation=_citation(hits[ref-1]["file"],hits[ref-1]["page"]) if 0<ref<=len(hits) else "No matching source"
            pairs.append((f"Source check {i}",_answer(v["pick"])+" · "+citation))
        if metadata.get("general_fallback"):
            pairs.append(("General knowledge","Used after no source was identified"))
        for hit in metadata.get("evidence",[]):
            label=_citation(hit["file"],hit["page"])
            evidence+=f'<blockquote><b>{_e(label)} · {_e(hit["kind"])}</b><p>{_e(hit["passage"])}</p></blockquote>'
    return f'<div class="sources">{sources}</div>' + _facts(pairs) + evidence


def _review(rows, private):
    filters = [("all", "All"), ("skip", "Skipped")]
    if not private:
        filters += [("wrong", "Incorrect"), ("miss", "Recognition mismatch"), ("visual", "Visuals")]
        if any("reference" in r.get("grade",{}) for r in rows):
            filters += [("nohit","Outside top six"),("general","General knowledge")]
    counts = {key: 0 for key, _ in filters}
    headers = (["No.", "Status", "Time"] if private
               else ["No.", "Question", "Format", "Outcome", "Recognition", "Time"])
    show_refs=private and any("source_references" in row for row in rows)
    show_click=show_refs and any("click_seconds" in row for row in rows)
    if show_refs:
        headers.insert(2,"Evidence")
    if show_click:
        headers[-1:]=["To click","Total time"]
    body = []
    for row in rows:
        tags = ["all"]
        number, seconds = _num(row.get("grade",{}).get("original_number",row.get("number"))), _seconds(row.get("seconds"))
        skipped = not row.get("submitted")
        if skipped:
            tags.append("skip")
        if private:
            status = "Skipped" if skipped else "Submitted"
            content = f"<td>{number}</td><td>{status}</td><td>{seconds}</td>"
            if show_refs:
                refs=[_e(_citation(h["file"],h["page"])) for h in row.get("source_references",[])]
                note="General knowledge" if row.get("general_fallback") else "No verified source"
                evidence="<br>".join(refs) or note
                status=_e(row.get("decision",status))
                click=f'<td>{_seconds(row.get("click_seconds"))}</td>' if show_click else ""
                content=f"<td>{number}</td><td>{status}</td><td>{evidence}</td>{click}<td>{seconds}</td>"
        else:
            grade = row.get("grade", {})
            if "reference" in grade:
                if not row.get("source_rank"):
                    tags.append("nohit")
                if row.get("verification",{}).get("general_fallback"):
                    tags.append("general")
            state, label, match = "pending", "Ungraded", _DASH
            if grade:
                if not row.get("recognized"):
                    tags.append("miss")
                match = "Mismatch" if "miss" in tags else "Match"
                if grade.get("visual"):
                    tags.append("visual")
                if grade.get("correct"):
                    state, label = "good", "Correct"
                elif not grade.get("skipped"):
                    state, label = "bad", "Incorrect"
                    tags.append("wrong")
            if skipped:
                state, label = "skip", "Skipped"
            kind = _KINDS.get(row.get("kind"), row.get("kind"))
            prompt = _e(row.get("prompt"))
            detail = _item_details(row, grade)
            content = (f'<td>{number}</td><td class="question"><details><summary>{prompt}</summary>'
                       f'{detail}</details></td><td>{_e(kind)}</td>'
                       f'<td><span class="badge {state}">{label}</span></td>'
                       f'<td class="{"badtext" if "miss" in tags else ""}">{match}</td><td>{seconds}</td>')
        for tag in tags:
            counts[tag] += 1
        assigned="" if private else row.get("grade",{}).get("reference",[""])[0]
        body.append(f'<tr data-tags="{" ".join(tags)}" data-file="{_e(assigned)}">{content}</tr>')
    buttons = "".join(f'<button type="button" data-filter="{key}" aria-pressed="{str(key=="all").lower()}">'
                      f'{label} <span>{counts[key]}</span></button>' for key, label in filters)
    instructions = "" if private else '<small>Open a question to compare its text, answer and checks.</small>'
    controls=""
    if not private:
        files=sorted({r["grade"]["reference"][0] for r in rows if r.get("grade",{}).get("reference")})
        selector=""
        if files:
            selector=('<select id="source" aria-label="Assigned study file"><option value="">All study files</option>'
                      +''.join(f'<option>{_e(name)}</option>' for name in files)+'</select>')
        controls=('<div class="search"><input id="find" type="search" aria-label="Search question number, wording or choices" '
                  'placeholder="Search questions or choices" autocomplete="off" spellcheck="false">'
                  +selector+'<output id="shown" aria-live="polite"></output></div>')
    empty = ' hidden' if rows else ''
    return ('<section class="card review"><h2>Question review</h2>' + instructions
            + controls+f'<div class="filters" role="group" aria-label="Filter questions">{buttons}</div>'
            + '<div class="scroll"><table id="items"><thead><tr>'
            + ''.join(f'<th scope="col">{name}</th>' for name in headers)
            + '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>'
            + f'<p role="status" id="empty"{empty}>No questions match this filter.</p></section>')


_SCRIPT = """
const buttons = document.querySelectorAll('[data-filter]');
const rows = document.querySelectorAll('#items tbody tr');
const find = document.getElementById('find');
const source = document.getElementById('source');
const shown = document.getElementById('shown');
const words = new Map();
if (find) for (const row of rows) {
  const fields = row.querySelectorAll('summary, .sources > div:first-child li');
  words.set(row, Array.from(fields, field => field.textContent.toLowerCase()).join(' '));
}
function filterRows() {
  const value = (find?.value || '').toLowerCase().trim();
  const filter = document.querySelector('[data-filter][aria-pressed=true]').dataset.filter;
  let count = 0;
  for (const row of rows) {
    const match = !value || row.cells[0].textContent === value || words.get(row)?.includes(value);
    row.hidden = !match || Boolean(source?.value && row.dataset.file !== source.value)
      || !row.dataset.tags.split(' ').includes(filter);
    if (!row.hidden) count++;
  }
  if (shown) shown.textContent = count + ' of ' + rows.length + ' shown';
  document.getElementById('empty').hidden = count > 0;
}
find?.addEventListener('input',filterRows);
source?.addEventListener('change',filterRows);
for (const button of buttons) {
  button.addEventListener('click', () => {
    for (const other of buttons) other.setAttribute('aria-pressed', String(button === other));
    filterRows();
  });
}
filterRows();
"""

_STYLE = """
*{box-sizing:border-box}
.search{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-top:16px}
.search input,.search select{padding:8px 12px;border:1px solid #a9bdbc;border-radius:8px;font:inherit;color:var(--ink);background:white}
.search input{flex:1;min-width:160px;max-width:460px}.search output{font-size:14px;color:var(--muted)}
@media print{.search{display:none}}
blockquote{margin:12px 0;padding:12px 15px;background:#effaf6;border-left:3px solid #006e63;overflow-wrap:anywhere}
blockquote p{margin-top:6px;white-space:pre-wrap}
:root{--ink:#102e35;--muted:#4e6871;--teal:#006e63;--line:#d6e2e2;--mint:#e0f5ee}
body{margin:0;background:#f3f7f7;color:var(--ink);font:15px/1.5 "Segoe UI",Arial,sans-serif;font-variant-numeric:tabular-nums}
header{background:var(--ink);color:white;padding:32px 0 28px}
main,header>div{width:min(1180px,94%);margin:auto}
header>div>span{font-size:13px;letter-spacing:2px;color:#a5e6d9;font-weight:600}
header p{margin:6px 0 0;color:#deeeec}
h1,h2,p{margin:0}
h1{font-size:34px;letter-spacing:-1px;display:flex;align-items:center;flex-wrap:wrap;gap:18px}
h2{font-size:19px;letter-spacing:-.3px;margin:0 0 10px}
small,.note{color:var(--muted);font-size:14px;display:block}
main{padding:22px 0 46px;display:grid;gap:18px;grid-template-columns:minmax(0,1fr)}
.metrics,.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px 24px;min-width:0}
.metrics,.pair,.sources{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px}
.pair,.sources{grid-template-columns:repeat(2,minmax(0,1fr))}
.metrics.private{grid-template-columns:repeat(3,minmax(0,1fr))}
.metrics>div{display:grid;align-content:start;gap:3px}
.metrics span{font-weight:600}
.metrics b{font-size:32px;letter-spacing:-1px;color:var(--teal)}
.bar{display:grid;grid-template-columns:1.8fr 1.5fr 72px 60px;align-items:center;gap:12px;margin:10px 0}
.bar span:nth-of-type(2),.bar strong{text-align:right}
progress{width:100%;height:10px;accent-color:var(--teal)}
dl{display:grid;grid-template-columns:minmax(95px,1fr) minmax(100px,1.4fr);gap:8px 20px;margin:14px 0}
dt{color:var(--muted)}dd{margin:0;text-align:right;font-weight:600;overflow-wrap:anywhere}
.machine summary{font-size:17px}
.note{padding:0 4px}
.attention{border-radius:10px;background:#fff1cd;padding:12px 18px;color:#714507;overflow-wrap:anywhere}
summary{cursor:pointer;font-weight:600}
summary::marker{color:var(--teal)}
button:focus-visible,summary:focus-visible{outline:3px solid #137dbe;outline-offset:3px}
button{background:white;border:1px solid var(--line);padding:7px 13px;border-radius:24px;font:inherit;cursor:pointer;color:var(--ink)}
button:hover{background:var(--mint)}
button[aria-pressed=true]{color:white;background:var(--teal);border-color:var(--teal)}
button span{font-weight:600;margin-left:5px}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;text-align:left;font-size:14px}
th{color:var(--muted);font-weight:600;background:#f3f7f7}
td,th{vertical-align:top;padding:13px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
td:last-child,th:last-child{text-align:right}
td.question{width:100%;min-width:310px;white-space:normal;overflow-wrap:anywhere}
.question details[open] summary{color:var(--teal)}
.sources{padding:14px;margin:14px 0;background:#f3f7f7;border-radius:10px;gap:14px}
.sources p,.sources ol{margin:5px 0 0}.sources ol{padding-left:20px}
.badge{display:inline-block;background:#ebf0f2;color:var(--ink);font-weight:600;font-size:13px;letter-spacing:0;padding:2px 10px;border-radius:20px}
.good{color:#006052;background:var(--mint)}.bad{background:#ffe9e5;color:#962b26}.badtext{color:#962b26;font-weight:600}
.skip{background:#fff1cd;color:#81510e}
#empty{text-align:center;padding:26px;color:var(--muted)}
@media(max-width:920px){.pair{grid-template-columns:minmax(0,1fr)}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}
.sources{grid-template-columns:minmax(0,1fr)}}
@media(max-width:540px){.card,.metrics{padding:14px}.bar{grid-template-columns:1fr 60px 55px}.bar progress{display:none}
h1{font-size:26px}.metrics.private{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media print{body,header{background:white;color:black}header p,header>div>span{color:black}
main,header>div{width:100%}.filters{display:none}.scroll{overflow:visible}td,th,td.question{min-width:0;padding:5px;white-space:normal}
tr,.card:not(.review),.metrics{break-inside:avoid}table{font-size:11px}.question{width:auto!important}}
"""


def render(path: Path) -> Path:
    """Create a sibling HTML document. Unknown modes use the private, minimal view."""
    path = Path(path)
    report = json.loads(path.read_text(encoding="utf-8-sig"))
    mode = report.get("mode")
    private = mode not in _MODES
    title = _MODES.get(mode, "Private practice")
    status = report.get("status")
    status = status if status in _STATES else "unknown"
    tone = "good" if status == "complete" else "skip"
    meta = ""
    if not private:
        try:
            when = datetime.strptime(report["started"], "%Y%m%d-%H%M%S-%f").strftime("%d %b %Y · %H:%M:%S")
        except (KeyError, TypeError, ValueError):
            when = _DASH
        meta = f'<p>{_e(report.get("model"))} &nbsp; / &nbsp; {_e(report.get("browser"))} &nbsp; / &nbsp; {when}</p>'
    script_hash = base64.b64encode(sha256(_SCRIPT.encode()).digest()).decode("ascii")
    content = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{script_hash}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MockLab · {title}</title><style>{_STYLE}</style></head>
<body><header><div><span>MOCKLAB &nbsp; / &nbsp; LOCAL REPORT</span>
<h1>{title}<span class="badge {tone}">{status.title()}</span></h1>{meta}</div></header>
<main>{_overview(report, private)}{_course(report)}{_review(report.get("items", []), private)}</main>
<script>{_SCRIPT}</script></body></html>"""
    output = path.with_suffix(".html")
    output.write_text(content, encoding="utf-8", newline="\n")
    return output
