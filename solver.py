"""Independent visual and text checks with bounded calculation and abstention."""
from __future__ import annotations
import re
from mathcheck import equivalent, solve_math
from evidence import color_check, table_check, compare_fractions, rate_check, confirm_options, numeric_evidence
from screen import norm


def schema(props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def same(a,b):
    if not a or not b or len(a)!=len(b):
        return False
    return all(equivalent(x,y) or (
        not any(c.isdigit() for c in x+y) and x.casefold().rstrip(".")==y.casefold().rstrip(".")
    ) for x,y in zip(a,b))


_CRITICAL = re.compile(
    r"\d+(?:[.,]\d+)*|[+\-×÷*/^=≠<>≤≥%$€£√±²³⁰¹⁴-⁹():]|"
    r"\b(?:no|not|never|none|only|except|without|unless|cannot|\w+n't|all|any|every|"
    r"true|false|correct|incorrect|excluded?|outside|inside|before|after|next|last|first|"
    r"most|least|more|less|fewer|larger|smaller|lower|higher|greater|largest|smallest|"
    r"highest|lowest|minimum|maximum|positive|negative|increase\w*|decrease\w*|"
    r"one|two|three|four|five|six|seven|eight|nine|ten|zero|x|y)\b", re.I)


def _critical(text):
    # Inspect signs and superscripts before Unicode normalization can flatten them.
    return _CRITICAL.findall(text.casefold().replace("−","-").replace("’","'"))


def _valid_options(q):
    labels = list(q.targets)
    if labels != list("ABCDEFGH"[:len(q.choices)]) or len(labels) != len(q.choices):
        return False
    if q.kind in ("single","tf","multi"):
        if len(labels)<2 or (q.kind=="tf" and len(labels)!=2):
            return False
    elif labels:
        return False
    options = {norm(c) for c in q.choices}
    return "" not in options and len(options)==len(labels)


def read_again(ai, model, q, image):
    if not _valid_options(q):
        return False
    props = {"question":{"type":"string"}}
    props.update({key:{"type":"string"} for key in q.targets})
    result = ai.chat(model,
        "Transcribe ONLY the exact question into question, including punctuation and all math symbols. "
        "If there are options copy the exact text for each key without the letter or period. "
        "Do not solve. Exclude format header, controls and exhibit labels.",
        schema(props), image, tokens=460)
    if not isinstance(result,dict) or result.keys()!=props.keys() or not all(
            isinstance(v,str) and v.strip() for v in result.values()):
        return False
    prompt = result["question"].strip()
    choices = [result[k].strip() for k in q.targets]
    if (not prompt or any(not c for c in choices) or len(prompt)>1600 or
        any(len(c)>320 for c in choices)):
        return False
    from difflib import SequenceMatcher
    if (_critical(prompt)!=_critical(q.prompt) or
            SequenceMatcher(None,norm(prompt),norm(q.prompt),autojunk=False).ratio()<.94):
        return False
    # Even one changed value or a pair of near-identical swapped options can
    # redirect a correct model answer to the wrong physical control.
    if any(norm(a)!=norm(b) or _critical(a)!=_critical(b) for a,b in zip(q.choices,choices)):
        return False
    q.prompt, q.choices = prompt, choices
    return True


def attempt(ai, model, q, image, index):
    if not _valid_options(q):
        return []
    labels = list(q.targets)
    order = labels if index != 1 else labels[::-1]
    methods = [
        "Read the screen carefully and solve from the original pixels. Check signs, numbers and labels.",
        "Solve independently. Test each possible answer against the question. Rule out incorrect alternatives.",
        "Double-check from scratch. Use a different calculation or counterexample. Pay attention to negation.",
    ]
    instruction = methods[index]
    if re.search(r"\b(?:overtakes?|overtook|passes|surpasses)\b",q.prompt,re.I) and re.search(
            r"\b(?:rank|position|runner|place)\b",q.prompt,re.I):
        instruction+=" Write the order mentally before and after the move. Count how many competitors remain ahead."
    props = {}
    if labels:
        instruction += " Return true for EACH correct option and false for EACH incorrect option."
        instruction += " Several choices can be correct." if q.kind=="multi" else " Exactly one option must be true."
        props = {k:{"type":"boolean"} for k in order}
    else:
        props = {"answer":{"type":"string"}}
        instruction += (" Return only the final number, without units, as answer. Use decimal notation."
                        if q.kind=="math" else " Give only the shortest complete answer. No explanation or punctuation.")
    props["certain"]={"type":"boolean"}
    instruction += " Set certain=false if there is insufficient evidence, ambiguity or material uncertainty."
    is_image = index!=1 or q.visual
    if index == 1 or not q.verified:
        instruction += "\nQuestion data:\n" + q.prompt + "\n" + "\n".join(
            f"{k}. {q.choices[ord(k)-65]}" for k in order)
    if index==2 and "sequence_prediction" in q.metadata:
        instruction += " A candidate pattern predicts " + q.metadata["sequence_prediction"] + ". Verify it."
    if q.visual:
        instruction += " Use the displayed figure or table, inspecting every label and value."
        if index and "pixel_counts" in q.metadata:
            instruction += " Independent pixel component counts: " + str(q.metadata["pixel_counts"])
        if index and "table" in q.metadata:
            instruction += " OCR table, one value per column: " + str(q.metadata["table"])
        if index and "clock" in q.metadata:
            instruction += (" Check the independent measurements. "+q.metadata["clock"]+
                            ". The minute hand turns six degrees per minute. The shorter hand advances with the minutes.")
    r = ai.chat(model,instruction,schema(props),image if is_image else None,seed=index,tokens=260)
    if not isinstance(r,dict) or r.keys()!=props.keys() or r.get("certain") is not True:
        return []
    if labels:
        if any(type(r[k]) is not bool for k in labels):
            return []
        picked = [k for k in labels if r.get(k) is True]
        if len(picked)!=1 and q.kind!="multi":
            return []
        return picked
    if not isinstance(r["answer"],str):
        return []
    value = r["answer"].strip()
    if not value or value=="?" or len(value)>650 or any(ord(c)<32 for c in value):
        return []
    if q.kind=="math" and not re.fullmatch(r"[+-]?(?:\d+(?:[.]\d+)?|[.]\d+)(?:%|/\d+)?",value):
        return []
    return [value]


def solve(ai, model, q, frame):
    image = frame.crop(q.crop)
    meta = q.metadata
    if not q.verified or (q.kind=="math" and not solve_math(q.prompt,[]) and
                         re.match(r"^(?:Calculate|Solve)\b", q.prompt, re.I)):
        meta["vision_transcription"] = True
        if not read_again(ai,model,q,image):
            return [], "Unresolved transcription"
    if q.visual:
        top = (q.field or next(iter(q.targets.values()))).y
        if meta.get("figure_box"):
            exhibit=frame.crop(meta["figure_box"])
        else:
            exhibit = frame.crop((50,q.crop[1]+93,950,top-36)) if top>q.crop[1]+145 else image
        if q.kind=="math":
            from evidence import grid_total
            computed=grid_total(q)
            if computed:
                value,note=computed
                meta.update(python=[value],calculation=note,independent_calculation=True)
                return [value],"Independent OCR and table totals agree"
        exact = color_check(exhibit,q) or table_check(q)
        if q.verified and q.kind=="single" and re.fullmatch(
                r"what time (?:does (?:the|this) clock (?:show|display)|is (?:shown|displayed) on (?:the|this) clock)\?",
                q.prompt,re.I):
            from clockface import read_clock
            reading=read_clock(exhibit,q.choices)
            if reading:
                exact,meta["clock"]=reading
    else:
        if q.verified and q.kind=="math":
            from wordmath import check_word_problem
            computed=check_word_problem(q.prompt)
            if computed:
                value,note=computed
                meta.update(python=[value],calculation=note,independent_calculation=True)
                return [value],"Two independent word problem calculations agree"
        exact = solve_math(q.prompt,q.choices) or rate_check(q) or numeric_evidence(q)
        if exact and q.prompt.lower().startswith("which expression ") and "when x" in q.prompt.lower():
            meta["expression_substitution"]=True
    if exact and q.choices and q.kind!="multi" and len(exact)!=1:
        return [], "Multiple possible answers"
    if exact:
        meta["python"] = exact
    votes = meta["checks"] = []
    for i in range(3):
        a = attempt(ai,model,q,image,i)
        votes.append(a)
        if not a:
            continue
        if exact and (same(a,exact) or (q.kind=="math" and "percent" in q.prompt.lower() and
                                      same([a[0].rstrip("%")],[exact[0].rstrip("%")]))):
            return exact, "Exact calculation and model agree"
        if not exact and any(same(a,b) for b in votes[:-1]):
            return a, "Independent checks agree"
    if exact and q.choices and confirm_options(q,exact):
        meta["independent_calculation"]=True
        return exact, "Two independent calculations agree"
    if exact and q.verified and not q.visual and compare_fractions(q,exact):
        meta["cross_multiplication"]=True
        return exact, "Two independent fraction comparisons agree"
    if exact and q.kind=="math" and q.verified and not q.visual:
        from mathcheck import verify_independently
        if verify_independently(q.prompt,exact[0]):
            meta["independent_calculation"]=True
            return exact, "Two independent calculations agree"
    return [], "Inconclusive checks"
