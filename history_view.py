"""Build a local run history for the model evaluations."""
from datetime import datetime
import json
from pathlib import Path
import re

from report_view import _e,_num,_pct,_seconds,_metric,_STYLE,_MODES,_STATES


def _reports(folder):
    for path in sorted(folder.glob("*.json"),reverse=True):
        if not re.fullmatch(r"\d{8}-\d{6}-\d{6}-[a-z]+-[a-zA-Z0-9.-]+\.json",path.name):
            continue
        if path.is_symlink() or not path.with_suffix(".html").is_file() or path.with_suffix(".html").is_symlink():
            continue
        try:
            report=json.loads(path.read_text(encoding="utf-8"))
            if report.get("status") not in _STATES-{"running"}:
                continue
            stamp=datetime.strptime(report["started"],"%Y%m%d-%H%M%S-%f")
            if not path.name.startswith(report["started"]+"-"):
                continue
            mode=report["mode"]
            data={k:int(report["summary"].get(k,0)) for k in (
                "graded","correct","skipped","submitted","recognized","processed")}
            data["seconds"]=float(report["summary"].get("seconds",0))
            data.update(name=path.stem,mode=mode,model=report["model"],browser=report["browser"],
                        time=stamp.strftime("%d %b %Y · %H:%M:%S"),status=report["status"])
            if mode=="course":
                data["backed"]=sum(bool(i["verification"].get("evidence")) for i in report["items"])
                data["fallback"]=sum(bool(i["verification"].get("general_fallback")) for i in report["items"])
                data["hits"]=sum(bool(i.get("source_rank")) for i in report["items"])
            yield data
        except (OSError,AttributeError,KeyError,TypeError,ValueError):
            continue


def history(folder:Path) -> Path:
    records=list(_reports(folder))
    full=[r for r in records if r["mode"]=="course" and r["graded"]==320 and r["status"]=="complete"]
    index=folder/"index.html"
    header=""
    if full:
        r=full[0]
        header=('<section class="card lead"><div><small>LATEST FULL COURSE ASSESSMENT</small>'
                +f'<h2>{r["correct"]} of {r["graded"]} correct</h2>'
                +f'<small>{_e(r["time"])} · {_e(r["model"])} · {_e(r["browser"])}</small></div>'
                +f'<a class="action" href="{r["name"]}.html">Review all 320 questions</a></section>'
                +'<section class="metrics">'
                +_metric("Overall accuracy",_pct(r["correct"],r["graded"]),
                         f'{r["submitted"]-r["correct"]} incorrect · {r["skipped"]} skipped')
                +_metric("Recognition",_pct(r["recognized"],r["graded"]),"Normalized screen match")
                +_metric("Source evidence",r["backed"],f'{r["fallback"]} used general knowledge')
                +_metric("Assigned page retrieved",r["hits"],"Within first six results")
                +'</section>')
        if len(full)>1:
            prev=full[1]
            header+=('<p class="note">The preceding <a href="'+prev["name"]+'.html">full course run</a> scored '
                     +str(prev["correct"])+'/320. Repeated runs use the same question bank. '
                     'Improvements after studying errors do not measure performance on new questions.</p>')
    tables=""
    for title,group in [
        ("Course assessments",["course"]),
        ("Mixed chapter checks",["mixed"]),
        ("Selected course retests",["review"]),
        ("Mixed-format tests",["benchmark","unseen","demo"]),
        ("Model comparison",["calibrate"])]:
        subset=[r for r in records if r["mode"] in group]
        if not subset:
            continue
        rows=[]
        for r in subset:
            n=r["graded"]
            mode=r["mode"]
            label="Course retest" if mode=="review" else _MODES.get(mode,"Private practice")
            name=r["name"]
            correct=f'{r["correct"]} / {n}' if n else "—"
            accuracy=_pct(r["correct"],n)
            tone="good" if r["status"]=="complete" else "skip"
            rows.append(f'<tr><td><a href="{name}.html">{_e(label)}</a><small>{_e(r["time"])}</small></td>'
                        f'<td>{_e(r["model"])}<small>{_e(r["browser"])}</small></td>'
                        f'<td><span class="badge {tone}">{_e(r["status"].title())}</span></td>'
                        f'<td>{correct}</td><td>{accuracy}</td><td>{r["skipped"]}</td>'
                        f'<td>{_seconds(r["seconds"])}</td><td><a href="{name}.json">JSON</a></td></tr>')
        tables+=('<section class="card"><h2>'+title+'</h2><div class="scroll"><table><thead><tr>'
                 +''.join('<th>'+s+'</th>' for s in ("Session","Model","Status","Correct","Accuracy","Skipped","Elapsed","Data"))
                 +'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div></section>')
    if not records:
        tables='<section class="card"><h2>No reports yet</h2>Complete a run and reopen this page from the control panel.</section>'
    markup=f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MockLab · Run history</title><style>{_STYLE}
a{{color:#006a60;font-weight:600;text-underline-offset:3px}}td small{{font-size:13px;margin-top:3px}}
.lead{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:14px;align-items:center}}
.lead h2{{font-size:28px;margin:1px 0}}.lead small:first-child{{letter-spacing:1px;color:var(--teal);font-weight:600;font-size:12px}}
.action{{padding:12px 20px;border-radius:9px;background:#006a60;color:white;text-decoration:none}}
</style></head><body><header><div><span>MOCKLAB &nbsp; / &nbsp; LOCAL REPORTS</span><h1>Run history</h1>
<p>Open a session to inspect decisions, timing and resource use.</p></div></header>
<main>{header}{tables}<p class="note">Accuracy includes skips. An interrupted session covers only its graded items.
Retests focus on previous mistakes, OCR differences and general knowledge cases. Only the first attempt at a new challenge set is independent.</p></main></body></html>"""
    tmp=index.with_suffix(".html.tmp")
    tmp.write_text(markup,encoding="utf-8")
    tmp.replace(index)
    return index


if __name__=="__main__":
    from backend import REPORTS
    print(history(REPORTS))
