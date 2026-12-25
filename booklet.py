"""Render a self-contained manual study booklet from an already shuffled question bank."""

import json
from pathlib import Path


def render(path: Path) -> Path:
    """Validate a bank, preserve its order, and write an offline HTML sibling."""
    path = Path(path)
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty JSON array of questions")
    bank = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Question {index} must be an object")
        for field in ("prompt", "file", "key"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"Question {index} has an invalid {field}")
        options = row.get("choices")
        if (not isinstance(options, list) or len(options) != 4
                or not all(isinstance(s, str) and s.strip() for s in options)
                or len({s.strip() for s in options}) != 4):
            raise ValueError(f"Question {index} requires four distinct options")
        if row["key"] not in ("A", "B", "C", "D"):
            raise ValueError(f"Question {index} needs an answer letter from A through D")
        if type(row.get("page")) is not int or row["page"] <= 0:
            raise ValueError(f"Question {index} needs a positive page or slide number")
        # Do not carry unrelated metadata or local directory names into the booklet.
        bank.append(dict(prompt=row["prompt"], choices=options, key=row["key"],
                         file=row["file"].replace("\\", "/").split("/")[-1], page=row["page"]))
    # This JSON goes inside a non-executable script element. Escape even closing tags.
    payload = json.dumps(bank, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    output = path.with_suffix(".html")
    if output == path:
        raise ValueError("The input path must differ from the HTML output")
    title = "E-Business practice" if path.stem == "E-Business-320" else "Practice booklet"
    output.write_text(_HTML.replace("Practice booklet", title).replace("__BANK__", payload), encoding="utf-8")
    return output


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>Practice booklet</title>
<style>
:root{--paper:#f6f6f1;--ink:#182d2a;--muted:#536967;--line:#d8e0db;--accent:#006c59;
 --light:#e5f5ee;--rose:#fff1e9;--red:#993a22;--shade:#f5f8f6;--gold:#a96a03}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.48 "Segoe UI",Arial,sans-serif}
button,select{font:inherit;color:inherit;cursor:pointer}
button{background:white;border:1px solid var(--line);font-weight:600;border-radius:9px;padding:9px 14px;display:inline-flex;align-items:center;gap:8px;justify-content:center}
button:hover:not(:disabled){border-color:var(--accent);background:var(--shade)}
button:disabled{cursor:default;opacity:.48}
button:focus-visible,select:focus-visible{outline:3px solid #2985c9;outline-offset:3px}
button.primary{background:var(--accent);border-color:var(--accent);color:white}
button.primary:hover:not(:disabled){background:#004f40}
button.quiet{border-color:transparent;background:transparent;color:var(--muted);font-size:14px}
button.marked{background:#fff3cc;color:#825300;border-color:#e6c683}
svg{display:block;flex-shrink:0;width:18px;height:18px;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;fill:none}
[hidden],#printout{display:none!important}
.wrap{width:min(1180px,94%);margin:auto}
.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.between{justify-content:space-between}
.muted,small{color:var(--muted)}
small{font-size:13px}
h1,h2,h3,p{margin:0}
h1{font:600 24px/1.25 Georgia,serif;letter-spacing:-.7px}
h2{font:500 clamp(24px,2.2vw,31px)/1.28 Georgia,serif;letter-spacing:-.4px;overflow-wrap:anywhere}
h3{font-size:16px;letter-spacing:-.2px}
.label{font-weight:700;font-size:12px;letter-spacing:1.2px;text-transform:uppercase;color:var(--accent)}
header{background:white;border-bottom:1px solid var(--line)}
header .wrap{min-height:82px;padding:14px 0}
.logo{display:grid;place-items:center;background:var(--ink);color:#b6edce;width:45px;height:45px;border-radius:13px}
.logo svg{width:29px;height:29px;stroke-width:1.5}
.panel{background:white;border:1px solid var(--line);border-radius:16px;box-shadow:0 3px 9px #18302a04}
.grid{display:grid;grid-template-columns:288px minmax(0,1fr);align-items:start;gap:24px;padding:26px 0 18px}
aside{display:grid;gap:16px;min-width:0}
.settings,.navigator{padding:19px}
.settings label{font-size:13px;font-weight:600;display:block;margin-bottom:6px}
select{display:block;width:100%;padding:9px 11px;border:1px solid var(--line);border-radius:8px;background:white;text-overflow:ellipsis}
.stats{margin-top:18px}
progress{appearance:none;accent-color:var(--accent);height:7px;border:none;border-radius:8px;width:100%;background:#e5eae5;display:block;margin:10px 0}
progress::-webkit-progress-bar{background:#e5eae5;border-radius:8px}
progress::-webkit-progress-value{background:var(--accent);border-radius:8px}
progress::-moz-progress-bar{background:var(--accent);border-radius:8px}
#filters{display:grid;grid-template-columns:1fr;gap:3px;margin-top:14px}
#filters button{border:0;padding:7px 10px;justify-content:space-between;width:100%;font-size:14px;color:var(--muted)}
#filters button[aria-pressed=true]{background:var(--light);color:var(--accent)}
#filters span{font-weight:500;font-variant-numeric:tabular-nums}
.pager button{padding:4px;border-radius:7px}
.pager{gap:5px}
#numbers{display:grid;grid-template-columns:repeat(6,1fr);gap:6px;margin:12px 0 10px}
#numbers button{padding:0 2px;min-width:0;min-height:32px;font-size:13px;font-weight:500;position:relative;border-radius:7px}
#numbers button[data-result=pending]{background:#e8eef8;color:#2d5183;border-color:#c9d9f0}
#numbers button[data-result=right]{background:var(--light);color:var(--accent);border-color:#b5dbca}
#numbers button[data-result=wrong],#numbers button[data-result=shown]{background:var(--rose);color:var(--red);border-color:#edcabf}
#numbers button[aria-current=true]{outline:2px solid var(--ink);outline-offset:1px;font-weight:700}
#numbers .flag:after{content:"";width:7px;height:7px;border-radius:50%;position:absolute;right:1px;top:1px;background:var(--gold)}
.legend{font-size:12px;color:var(--muted);gap:12px}
.legend i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px}
.workspace{min-width:0}
.sheet{padding:clamp(22px,3vw,38px)}
#question h2{margin:19px 0 26px;white-space:pre-wrap}
#mark{font-size:14px;padding:7px 11px}
#mark[aria-pressed=true] svg{fill:currentColor}
.choices{display:grid;gap:11px}
.choices button{display:flex;text-align:start;justify-content:flex-start;gap:15px;font-size:17px;font-weight:500;padding:13px 17px;min-height:62px;border-radius:11px;width:100%;overflow-wrap:anywhere}
.letter{flex:none;display:grid;place-items:center;width:33px;height:33px;border-radius:8px;background:#eff3f0;color:var(--muted);font-size:15px;font-weight:650}
.choices button[aria-pressed=true]{border-color:var(--accent);background:#f2faf6;box-shadow:inset 0 0 0 1px var(--accent)}
.choices button[aria-pressed=true] .letter,.choices button.right .letter{background:var(--accent);color:white}
.choices button:disabled{opacity:1}
.choices button.right{border-color:var(--accent);background:var(--light)}
.choices button.wrong{border-color:var(--red);box-shadow:none;background:var(--rose)}
.choices button.wrong .letter{background:var(--red);color:white}
.choiceText{flex:1;min-width:0;white-space:pre-wrap}
.tag{font-size:13px;color:var(--accent);font-weight:650}
.wrong .tag{color:var(--red)}
.feedback{margin-top:17px;padding:13px 16px;background:var(--light);border-radius:10px;color:#095946;overflow-wrap:anywhere}
.feedback.review{background:var(--rose);color:var(--red)}
.feedback small{display:block;margin-top:4px;color:inherit}
.tools{border-top:1px solid var(--line);margin-top:26px;padding-top:19px;justify-content:space-between}
.tools button{min-height:42px}
.hint{margin:18px 0 3px;text-align:center;color:var(--muted);font-size:13px}
.scorebox{display:grid;grid-template-columns:repeat(3,1fr);margin:24px 0;gap:12px}
.scorebox div{padding:18px;background:var(--shade);border-radius:12px;overflow-wrap:anywhere}
.scorebox div:first-child{background:var(--light);color:var(--accent)}
.scorebox b{display:block;font:500 34px Georgia,serif;margin-top:7px}
#results h2,#empty h2{margin:10px 0 14px}
.scorerow{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:14px;padding:14px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.scorerow small{display:block}
.scorerow button{padding:6px 11px;font-size:14px}
.scorerow button:disabled{visibility:hidden}
footer.wrap{display:flex;align-items:center;justify-content:space-between;color:var(--muted);font-size:13px;gap:10px;margin-bottom:24px}
.reset{padding:12px 16px;background:#fff5dd;border-radius:10px;margin:14px auto 0}
@media(max-width:960px){
 .grid{grid-template-columns:255px minmax(0,1fr);gap:15px}
 .settings,.navigator{padding:15px}
 .sheet{padding:22px}
 .tools button{padding:8px 11px}
 .tools .row{gap:6px}
}
@media(max-width:810px){
 .wrap{width:min(94%,680px)}
 .grid{display:flex;flex-direction:column;padding-top:15px;align-items:stretch}
 aside{display:contents}
 .navigator{order:2}
 .hint{display:none}
 .stats{margin-top:10px}
 .settings label{display:none}
 .settings{padding:12px 14px}
 #filters{grid-template-columns:repeat(4,1fr);margin-top:9px}
 #filters button{padding:7px;gap:6px;font-size:13px}
 #numbers{grid-template-columns:repeat(8,1fr)}
 #numbers button{min-height:39px}
 .scorebox div{padding:12px}
 .scorebox b{font-size:27px}
}
@media(max-width:560px){
 header .wrap{padding:11px 0;gap:8px;min-height:0}
 h1{font-size:20px}
 .logo{display:none}
 .actions{gap:5px}
 .actions button{padding:8px 11px;font-size:14px}
 .wide{display:none}
 .sheet{padding:17px}
 #question h2{margin:13px 0 19px;font-size:23px}
 .choices{gap:8px}
 .choices button{font-size:16px;padding:10px;min-height:52px;gap:10px}
 .letter{width:29px;height:29px}
 .tag{font-size:11px;max-width:60px}
 #filters{grid-template-columns:repeat(2,1fr)}
 #filters button{padding:5px 9px}
 .tools{gap:8px;padding-top:14px;margin-top:18px}
 .tools button{font-size:14px;padding:8px 10px}
 .tools .row{gap:4px}
 .scorebox{gap:6px}
 .scorebox div{font-size:13px;padding:9px}
 .scorebox b{font-size:24px}
 .scorebox small{font-size:12px}
 .scorerow{gap:7px}
 .label{font-size:11px}
 footer.wrap{align-items:flex-start}
 footer button{white-space:nowrap}
}
@page{size:auto;margin:16mm}
@media print{
 body{background:white;color:black;font-size:11pt}
 body>:not(#printout){display:none!important}
 #printout{display:block!important}
 #printout h1{font-size:19pt;margin-bottom:6pt}
 #printout article{margin:14pt 0;break-inside:avoid;overflow-wrap:anywhere}
 #printout article p{margin:2pt 0 0 15pt}
 #printout section{break-before:page}
 #printout ol{columns:2;column-gap:8mm;padding:0;list-style:none}
 #printout li{font-size:10pt;break-inside:avoid;overflow-wrap:anywhere;padding-bottom:4pt}
}
</style>
</head>
<body>
<svg width="0" height="0" aria-hidden="true" style="position:absolute;width:0;height:0">
 <symbol id="book" viewBox="0 0 24 24"><path d="M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14M5 9h4m-4 4h3m7-2 1.5 1.5L20 9"/></symbol>
 <symbol id="printer" viewBox="0 0 24 24"><path d="M6 9V3h12v6M6 17H3V9h18v8h-3M6 14h12v7H6zM17 11.5h1"/></symbol>
 <symbol id="flag" viewBox="0 0 24 24"><path d="M6 20V4h12v16l-6-4z"/></symbol>
 <symbol id="left" viewBox="0 0 24 24"><path d="m15 5-7 7 7 7"/></symbol>
 <symbol id="right" viewBox="0 0 24 24"><path d="m9 5 7 7-7 7"/></symbol>
</svg>
<header><div class="row between wrap">
 <div class="row"><div class="logo"><svg aria-hidden="true"><use href="#book"/></svg></div>
 <div><h1>Practice booklet</h1><small id="total"></small></div></div>
 <div class="row actions">
 <button id="print" aria-label="Print filtered questions with a separate answer key" title="Print filtered questions with a separate answer key"><svg aria-hidden="true"><use href="#printer"/></svg><span class="wide">Print</span></button>
 <button class="primary" id="score">Score answers</button>
 </div>
</div></header>
<div class="wrap reset row between" id="resetBox" hidden>
 <span>Clear all answers and marks across every source?</span>
 <div class="row"><button id="cancel">Keep progress</button><button class="primary" id="confirm">Clear all</button></div>
</div>
<main class="grid wrap">
<aside>
 <section class="panel settings" aria-label="Practice settings">
  <label for="source">Study source</label>
  <select id="source" aria-label="Study source"><option value="">All sources</option></select>
  <div class="stats row between"><h3>Progress</h3><small id="count"></small></div>
  <progress id="progress" aria-label="Answered"></progress>
  <small id="checked"></small>
  <nav id="filters" aria-label="Question filters"></nav>
 </section>
 <section class="panel navigator">
  <div class="row between"><h3>Question map</h3>
   <div class="row pager">
    <button id="backPage" aria-label="Previous group"><svg aria-hidden="true"><use href="#left"/></svg></button>
    <button id="nextPage" aria-label="Next group"><svg aria-hidden="true"><use href="#right"/></svg></button>
   </div>
  </div>
  <small id="range"></small>
  <nav id="numbers" aria-label="Jump to a question"></nav>
  <div class="row legend">
   <span><i style="background:#7497cb"></i>Pending</span>
   <span><i style="background:var(--accent)"></i>Correct</span>
   <span><i style="background:var(--red)"></i>Review</span>
  </div>
 </section>
</aside>
<div class="workspace">
 <section id="question" class="panel sheet" aria-labelledby="prompt">
  <div class="row between">
   <div class="label" id="position"></div>
   <button id="mark" aria-pressed="false"><svg aria-hidden="true"><use href="#flag"/></svg><span>Mark</span></button>
  </div>
  <h2 id="prompt" dir="auto" tabindex="-1"></h2>
  <div class="choices" id="choices" role="group" aria-labelledby="prompt"></div>
  <div class="feedback" id="feedback" role="status" hidden>
   <b id="outcome"></b>
   <small id="reference"></small>
  </div>
  <div class="row tools">
   <button id="prev" aria-label="Previous question"><svg aria-hidden="true"><use href="#left"/></svg><span class="wide">Previous</span></button>
   <div class="row">
    <button id="check" class="primary">Show answer</button>
    <button id="next"><span>Next</span><svg aria-hidden="true"><use href="#right"/></svg></button>
   </div>
  </div>
 </section>
 <section id="results" class="panel sheet" aria-labelledby="resultTitle" hidden>
  <div class="label">Session results</div>
  <h2 id="resultTitle" tabindex="-1">Your score</h2>
  <p class="muted" id="resultText"></p>
  <div class="scorebox" id="summary"></div>
  <h3>By source</h3><div id="breakdown"></div>
  <div class="row tools"><button id="resume">Resume</button><div class="row">
   <button id="unanswered">Unanswered</button><button id="review" class="primary">Review answers</button>
  </div></div>
 </section>
 <section id="empty" class="panel sheet" hidden>
  <h2 id="emptyTitle"></h2>
  <p id="emptyText" class="muted"></p>
  <div class="tools"><button id="all" class="primary">View all questions</button></div>
 </section>
 <p class="hint" id="shortcuts">A–D to choose an answer &nbsp; · &nbsp; ← → to move &nbsp; · &nbsp; M to mark</p>
</div>
</main>
<footer class="wrap">
 <span>Answers and marks stay in this tab. Reloading clears them.</span>
 <button class="quiet" id="reset">Start over</button>
</footer>
<div id="printout"></div>
<noscript>This local booklet requires JavaScript to display the questions.</noscript>
<script type="application/json" id="bank">__BANK__</script>
<script>
"use strict";
const $ = id => document.getElementById(id);
const bank = JSON.parse($("bank").textContent), ids = bank.map((_, i) => i);
const files = [...new Set(bank.map(q => q.file))].sort((a,b) => a.localeCompare(b, "en", {numeric:true}));
const labels = {all:"All",new:"Unanswered",review:"Review",marked:"Marked"};
const letters = "ABCD", pageSize = 24;
const fresh = () => ({choice:"", seen:false, marked:false});
let state = ids.map(fresh), active = 0, filter = "all", page = 0, results = false;
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
function reference(q) {
  return q.file + " · " + (/\.(pptx?|pptm|ppsx|odp)$/i.test(q.file) ? "Slide " : "Page ") + q.page;
}
const scope = () => ids.filter(i => !$("source").value || bank[i].file === $("source").value);
function result(i) {
  const item = state[i];
  if (!item.seen) return item.choice ? "pending" : "new";
  if (!item.choice) return "shown";
  return item.choice === bank[i].key ? "right" : "wrong";
}
function matches(i, mode = filter) {
  if (mode === "marked") return state[i].marked;
  if (mode === "new") return !state[i].choice;
  if (mode === "review") return ["wrong","shown"].includes(result(i));
  return true;
}
// Keep the active card in view until the user navigates, even after a filter stops matching.
function pool() {return scope().filter(i => matches(i) || (!results && i === active));}
function stats(list) {
  const answered = list.filter(i => state[i].choice).length;
  const correct = list.filter(i => result(i) === "right").length;
  const wrong = list.filter(i => result(i) === "wrong").length;
  const shown = list.filter(i => result(i) === "shown").length;
  return {answered, correct, wrong, shown, checked:correct+wrong, left:list.length-answered};
}
function button(text, action) {
  const b = make("button", text);
  b.onclick = action;
  return b;
}
function jump(i, scroll = true) {
  active = i;
  results = false;
  page = Math.max(0, Math.floor(pool().indexOf(i) / pageSize));
  draw();
  if (scroll && i !== undefined) {
    $("prompt").focus({preventScroll:true});
    if ($("question").getBoundingClientRect().top < 0) $("question").scrollIntoView({block:"start"});
  }
}
function changeFilter(mode) {
  filter = mode;
  jump(scope().find(i => matches(i)), false);
}
function drawMap() {
  const list = pool();
  const pages = Math.ceil(list.length / pageSize);
  page = Math.max(0, Math.min(page, pages-1));
  $("backPage").disabled = !page;
  $("nextPage").disabled = page + 1 >= pages;
  $("range").textContent = list.length ? "Group " + (page+1) + " of " + pages : "No matching questions";
  const nodes = list.slice(page*pageSize, (page+1)*pageSize).map(i => {
    const b = button(i+1, () => jump(i));
    b.dataset.result = result(i);
    b.setAttribute("aria-current", String(!results && i === active));
    if (state[i].marked) b.classList.add("flag");
    b.title = "Question " + (i+1) + " · " + ({new:"Unanswered", pending:"Pending", right:"Correct",
      wrong:"Incorrect", shown:"Answer shown"})[result(i)] + (state[i].marked ? " · Marked" : "");
    b.setAttribute("aria-label",b.title);
    return b;
  });
  $("numbers").replaceChildren(...nodes);
}
function drawStatus() {
  const list = scope(), s = stats(list);
  $("count").textContent = s.answered + " of " + list.length + " answered";
  $("progress").max = list.length || 1;
  $("progress").value = s.answered;
  $("checked").textContent = s.checked ? s.correct + " correct out of " + s.checked + " checked" : "No answers checked yet";
  for (const mode of Object.keys(labels)) {
    const b = $("filter-"+mode);
    b.setAttribute("aria-pressed",String(mode === filter));
    b.lastChild.textContent = list.filter(i => matches(i,mode)).length;
  }
  $("print").disabled = !list.some(i => matches(i));
  drawMap();
}
function drawQuestion() {
  const q = bank[active], st = state[active], list = pool(), pos = list.indexOf(active);
  $("position").textContent = "Question " + (active+1) + " of " + bank.length;
  $("prompt").textContent = q.prompt;
  $("mark").classList.toggle("marked",st.marked);
  $("mark").setAttribute("aria-pressed",String(st.marked));
  $("mark").lastElementChild.textContent = st.marked ? "Marked" : "Mark";
  $("choices").replaceChildren(...q.choices.map((text,index) => {
    const letter = letters[index], selected = st.choice === letter;
    const b = button("",() => choose(letter));
    const option = make("span", text, "choiceText");
    option.dir = "auto";
    b.append(make("span",letter,"letter"), option);
    b.setAttribute("aria-pressed",String(selected));
    if (st.seen) {
      b.disabled = true;
      if (letter === q.key) {
        b.className = "right";
        b.append(make("span","Correct","tag"));
      } else if (selected) {
        b.className = "wrong";
        b.append(make("span","Your choice","tag"));
      }
    }
    return b;
  }));
  $("feedback").hidden = !st.seen;
  if (st.seen) {
    const right = result(active) === "right";
    $("feedback").classList.toggle("review",!right);
    $("outcome").textContent = right ? "Correct · " + q.key
      : st.choice ? "You chose " + st.choice + " · Correct answer " + q.key : "Answer " + q.key + " · Unscored";
    $("reference").textContent = reference(q);
  }
  $("prev").disabled = pos < 1;
  $("check").textContent = st.seen ? "Try again" : st.choice ? "Check answer" : "Show answer";
  $("check").classList.toggle("primary",!st.seen);
  $("next").classList.toggle("primary",st.seen);
  $("next").firstElementChild.textContent = pos+1 === list.length ? "Results" : "Next";
}
function draw() {
  const playing = !results && active !== undefined;
  $("question").hidden = !playing;
  $("shortcuts").hidden = !playing;
  $("results").hidden = !results;
  $("empty").hidden = playing || results;
  drawStatus();
  if (playing) drawQuestion();
  else if (!results) {
    $("emptyTitle").textContent = ({review:"Nothing to review", new:"All questions answered", marked:"No marks yet"})[filter] || "No questions";
    $("emptyText").textContent = ({review:"Incorrect answers and answers revealed without a choice appear here.",
      new:"Score your answers to see how you did.", marked:"Use Mark on a question to revisit it later."})[filter] || "";
  }
}
function choose(letter) {
  if (results || active === undefined || state[active].seen) return;
  state[active].choice = letter;
  draw();
  $("choices").children[letters.indexOf(letter)].focus({preventScroll:true});
}
function score() {
  const list = scope();
  for (const i of list) if (state[i].choice) state[i].seen = true;
  results = true;
  const s = stats(list);
  $("resultTitle").textContent = s.answered ? s.correct + " of " + s.answered + " answered correctly" : "No answers selected yet";
  $("resultText").textContent = "Score covers all selected answers in " + ($("source").value || "all sources") +
    ". Questions revealed without a choice are unscored.";
  const cells = [["Accuracy",s.answered ? Math.round(100*s.correct/s.answered)+"%" : "—"],
                 ["Incorrect",s.wrong],["Unanswered",s.left]];
  $("summary").replaceChildren(...cells.map(([title,n]) => {
    const div = make("div"); div.append(make("small",title),make("b",n)); return div;
  }));
  $("breakdown").replaceChildren();
  for (const file of files) {
    const part = list.filter(i => bank[i].file === file);
    if (!part.length) continue;
    const r = stats(part);
    const row = make("div",undefined,"scorerow"), detail = make("div");
    detail.append(make("b",file),make("small",r.correct + " correct · " + r.wrong + " incorrect · " + r.left + " unanswered"));
    const b = button("Review",() => {$("source").value = file; changeFilter("review");});
    b.disabled = !(r.wrong + r.shown);
    row.append(detail,b); $("breakdown").append(row);
  }
  $("review").disabled = !(s.wrong + s.shown);
  $("unanswered").disabled = !s.left;
  draw();
  $("resultTitle").focus({preventScroll:true});
}
function move(delta) {
  if (active === undefined || results) return;
  const list = pool(), index = list.indexOf(active) + delta;
  if (index >= list.length) score();
  else if (index >= 0) jump(list[index]);
}
$("total").textContent = bank.length + " questions · " + files.length + (files.length === 1 ? " source" : " sources");
for (const file of files) $("source").add(new Option(file,file));
for (const [mode,name] of Object.entries(labels)) {
  const b = button(name,() => changeFilter(mode));
  b.id = "filter-"+mode; b.append(make("span"));
  $("filters").append(b);
}
$("source").onchange = () => changeFilter("all");
$("all").onclick = () => changeFilter("all");
$("resume").onclick = () => {filter = "all"; jump(active ?? scope()[0]);};
$("review").onclick = () => changeFilter("review");
$("unanswered").onclick = () => changeFilter("new");
$("backPage").onclick = () => {page--;drawMap();};
$("nextPage").onclick = () => {page++;drawMap();};
$("score").onclick = score;
$("check").onclick = () => {
  const item = state[active];
  if (item.seen) item.choice = "";
  item.seen = !item.seen;
  draw();
};
$("mark").onclick = () => {state[active].marked = !state[active].marked;draw();};
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
$("reset").onclick = () => {
  $("resetBox").hidden = false; $("cancel").focus();
};
$("cancel").onclick = () => {$("resetBox").hidden = true;};
$("confirm").onclick = () => {
  $("resetBox").hidden = true;
  state = ids.map(fresh); $("source").value = ""; changeFilter("all");
};
document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey || e.repeat || e.target.tagName === "SELECT" ||
      !$("resetBox").hidden || active === undefined || results) return;
  if (/^[abcd]$/i.test(e.key)) choose(e.key.toUpperCase());
  else if (e.key.toLowerCase() === "m") $("mark").click();
  else if (e.key === "ArrowRight") move(1);
  else if (e.key === "ArrowLeft") move(-1);
  else return;
  e.preventDefault();
});
function worksheet() {
  const list = scope().filter(i => matches(i));
  const sheet = $("printout"), key = make("section"), answers = make("ol");
  sheet.replaceChildren(make("h1","Practice booklet"),make("p",($("source").value || "All sources") + " · " +
    labels[filter] + " · " + list.length + " questions"));
  for (const i of list) {
    const q = bank[i], item = make("article");
    item.append(make("b",(i+1) + ". " + q.prompt));
    q.choices.forEach((c,j) => item.append(make("p",letters[j] + ".  " + c)));
    sheet.append(item);
    const entry = make("li");
    entry.append(make("b",(i+1) + ". " + q.key + "  "),make("span",reference(q)));
    answers.append(entry);
  }
  key.append(make("h1","Answer key"),answers); sheet.append(key);
}
$("print").onclick = () => {worksheet(); window.print();};
window.addEventListener("beforeprint",worksheet);
window.addEventListener("afterprint",() => $("printout").replaceChildren());
draw();
</script>
</body>
</html>"""
