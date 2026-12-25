"""The scorer is accessed only after the run, never as input for answering."""
import contextlib
from datetime import datetime
import statistics
import time

from backend import REPORTS, check, save_json, Stopped
from screen import browser_session, OCR, norm
from report_view import render
from recognize import Unreadable, recognize
from solver import solve
from evidence import read_table


def summarize(report):
    records = report["items"]
    durations = sorted(row["seconds"] for row in records)
    summary = {"processed":len(records),
               "submitted":sum(r["submitted"] for r in records),
               "skipped":sum(not r["submitted"] for r in records),
               "mean_seconds":round(statistics.mean(durations),3) if durations else None,
               "median_seconds":round(statistics.median(durations),3) if durations else None,
               "p95_seconds":durations[(95*len(durations)-1)//100] if durations else None}
    graded = [r for r in records if "grade" in r]
    summary.update(graded=len(graded), correct=sum(r["grade"]["correct"] for r in graded),
                   recognized=sum(r["recognized"] for r in graded),
                   visuals=sum(r["grade"]["visual"] for r in graded),
                   visual_correct=sum(r["grade"]["visual"] and r["grade"]["correct"] for r in graded))
    summary["formats"] = {
        k:{"n":len(items),"correct":sum(r["grade"]["correct"] for r in items)}
        for k in sorted({r["grade"]["kind"] for r in graded})
        if (items:=[r for r in graded if r["grade"]["kind"]==k])}
    return summary


def assess(ai, model, mode, browser, stop, emit, monitor=None, offset=None, count=None):
    from fixture import Exam
    start = time.monotonic()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    search=None
    if mode in {"course","review"}:
        from library import update_index
        details=update_index(stop,emit)
        if details["passages"]:
            from retrieval import Search
            search=Search()
        else:
            raise RuntimeError("The course test requires local study sources.")
    size = count or {"calibrate":12, "demo":5, "benchmark":100, "unseen":15, "course":320}.get(mode)
    report = {"started":stamp,"mode":mode,"browser":browser,"model":model,
              "planned":size,"status":"running","items":[]}
    path = REPORTS / f"{stamp}-{mode}-{model.replace(':','-')}.json"
    if mode in {"course","review"}:
        from course import Course,review_items
        numbers=None
        if mode=="review":
            numbers,report["original_report"]=review_items(REPORTS)
            report["planned"]=size=len(numbers)
        fixture = Course(limit=size,offset=offset or 0,numbers=numbers)
        report["library"]=details
    elif mode=="unseen":
        from unseen import Unseen
        fixture = Unseen()
    else:
        first = offset if offset is not None else (100 if mode=="calibrate" else 0)
        fixture = Exam(limit=size,offset=first)
    first_calls, first_tokens = ai.calls,ai.tok
    seen = set()
    ocr = OCR()
    with fixture as site:
        try:
            with browser_session(browser,site.url,stop) as screen:
                index = 0
                previous = None
                while True:
                    check(stop)
                    t0 = time.monotonic()
                    im, digest = screen.stable(previous)
                    try:
                        q = recognize(ocr, im)
                    except Unreadable as exc:
                        raise RuntimeError(str(exc)) from exc
                    if q is None:
                        if index==0 or index!=report["planned"]:
                            raise RuntimeError("The practice session ended unexpectedly.")
                        report["status"] = "complete"
                        break
                    if not report["planned"]:
                        report["planned"] = q.total
                    if q.number != index+1 or q.total!=report["planned"]:
                        raise RuntimeError("Unexpected or repeated question number. Stopped before input.")
                    read_table(ocr,im,q)
                    t1 = time.monotonic()
                    emit(f"{model}   Checking question {q.number}", index, q.total)
                    fingerprint = q.identity(im)
                    if fingerprint in seen:
                        answer, reason = [], "Repeated question"
                    elif search is not None:
                        from grounded import ground
                        answer, reason = ground(ai,model,q,im,search)
                    else:
                        answer, reason = solve(ai,model,q,im)
                    seen.add(fingerprint)
                    t2 = time.monotonic()
                    check(stop)
                    screen.submit(im,q,answer)
                    screen.page.wait_for_timeout(120)
                    screen.guard()
                    previous = digest
                    index += 1
                    item = {"number":q.number, "kind":q.kind, "fingerprint":fingerprint,
                            "visual_detected":q.visual, "ocr_passes":q.passes, "verified_ocr":q.verified,
                            "submitted":bool(answer),"decision":reason,
                            "seconds":round(time.monotonic()-t0,3),
                            "read_seconds":round(t1-t0,3),"solve_seconds":round(t2-t1,3)}
                    item.update(prompt=q.prompt,choices=q.choices,answer=answer,verification=q.metadata)
                    report["items"].append(item)
                    save_json(path,report)
                    emit(f"{model}   Processed {index} of {q.total}",index,q.total)
        except Stopped:
            report["status"] = "stopped"
            raise
        except Exception as exc:
            report["status"] = "stopped" if stop.is_set() else "interrupted"
            report["error_type"] = type(exc).__name__
            if stop.is_set():
                raise Stopped() from None
            raise
        finally:
            ocr.pool.shutdown(wait=True)
            ocr.tess.End()
            if site:
                gradebook = site.results()
                for row,grade in zip(report["items"],gradebook):
                    row["grade"] = grade
                    if "reference" in grade:
                        retrieved=row.get("verification",{}).get("retrieved",[])
                        row["source_rank"]=next((j+1 for j,h in enumerate(retrieved[:6])
                            if (h["file"],h["page"])==tuple(grade["reference"])),None)
                    row["recognized"] = (row["kind"]==grade["kind"] and
                        row["visual_detected"]==grade["visual"] and
                        [norm(x) for x in [row["prompt"],*row["choices"]]] ==
                        [norm(x) for x in [grade["prompt"],*grade["choices"]]])
                if report["status"]=="complete" and len(gradebook)!=size:
                    report["status"]="missing submissions"
            report["summary"] = summarize(report)
            report["summary"].update(seconds=round(time.monotonic()-start,3),
                                     calls=ai.calls-first_calls,tokens=ai.tok-first_tokens)
            if monitor:
                report["resources"] = monitor.snapshot()
            if report["status"]=="complete":
                with contextlib.suppress(Exception):
                    info = ai.request("ps",timeout=4)["models"][0]
                    report["loaded"] = {k:info.get(k) for k in ("name","digest","size","size_vram","context_length")}
            save_json(path,report)
            render(path)
    return report
