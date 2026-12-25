"""Single-session dispatcher shared by the Windows controls and CLI."""
import argparse
import json
import threading
from backend import HOME, REPORTS, LocalAI, Stopped, check, save_json
from resources import Monitor, hardware
from session import assess

PREFERENCE = HOME/"selection.json"


def preferred(reports):
    complete = [r for r in reports if r["status"]=="complete" and r["summary"]["graded"]==12]
    if not complete:
        raise RuntimeError("No complete model comparison. Check local reports.")
    def rank(r):
        s = r["summary"]
        return (s["correct"],-(s["submitted"]-s["correct"]),s["recognized"],-s["median_seconds"])
    winner = max(complete,key=rank)["model"]
    selection = {"model":winner,"hardware":hardware(),
                 "method":"12 separate calibration items. Rank by correct count, fewer wrong submissions, recognition, then median time.",
                 "runs":[{k:r[k] for k in ("model","started","summary","loaded") if k in r} for r in complete]}
    save_json(PREFERENCE,selection)
    return winner


def compare(ai, installed, browser, stop, emit):
    results = []
    for index,tag in enumerate(installed):
        check(stop)
        def progress(message,current,total):
            emit(message,index*12+current,12*len(installed))
        with Monitor() as monitor:
            results.append(assess(ai,tag,"calibrate",browser,stop,progress,monitor))
    return preferred(results)


def run(mode,browser,model,stop,emit):
    if mode not in {"demo","benchmark","calibrate","unseen","course","review","index"}:
        raise RuntimeError("Invalid session type.")
    try:
        check(stop)
        REPORTS.mkdir(parents=True,exist_ok=True)
        if mode=="index":
            from library import update_index
            result=update_index(stop,emit)
            return f"{len(result['files'])} files, {result['pages']} pages and slides, {result['passages']} passages. Updated {len(result['rebuilt'])} files."
        emit("Starting local inference and checking hardware.",0,0)
        check(stop)
        with LocalAI(stop) as ai:
            check(stop)
            installed = ai.installed()
            check(stop)
            if not installed:
                raise RuntimeError("Run Setup.cmd first. No supported local model is installed.")
            if mode=="calibrate":
                tag = compare(ai,installed,browser,stop,emit)
                return f"Compared {len(installed)} models. Automatic selection is now {tag}."
            if model == "auto":
                try:
                    saved = json.loads(PREFERENCE.read_text(encoding="utf-8-sig"))
                    model = saved.get("model") if isinstance(saved,dict) else None
                except (OSError,ValueError,RecursionError):
                    model = None
                if not isinstance(model,str) or model not in installed:
                    model = compare(ai,installed,browser,stop,emit)
            check(stop)
            if model not in installed:
                raise RuntimeError("Selected model unavailable. Run Setup.cmd.")
            with Monitor() as monitor:
                report = assess(ai,model,mode,browser,stop,emit,monitor)
            if report["status"]!="complete":
                raise RuntimeError("Incomplete session. Check the latest local report.")
            return f"Finished {report['summary']['processed']} questions. Report saved locally."
    except Stopped:
        return "Session stopped."
    except Exception as exc:
        if stop.is_set():
            return "Session stopped."
        if isinstance(exc,RuntimeError):
            raise
        # Library tracebacks can contain a tokenized URL. Keep them out of the panel.
        raise RuntimeError(f"{type(exc).__name__} during the session. Check setup and the latest local report.") from exc


if __name__=="__main__":
    args = argparse.ArgumentParser(description="Evaluate the local models on the bundled mock tests")
    args.add_argument("mode",choices=("demo","benchmark","calibrate","unseen","course","review","index"))
    args.add_argument("--browser",default="chromium",choices=("chromium","chrome","brave","firefox"))
    args.add_argument("--model",default="auto")
    opts=args.parse_args()
    stop = threading.Event()
    print(run(opts.mode,opts.browser,opts.model,stop,lambda msg,*_:print(msg,flush=True)))
