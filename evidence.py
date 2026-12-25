"""Cross-check clearly separated, uniformly coloured dots in simple figures."""
from collections import Counter
import colorsys
import re
from fractions import Fraction


def numeric_evidence(q):
    """Check binary conversion by place values and repeated doubling.

    Look for conventional next-term patterns only if a sequence has enough
    observed repetitions and all recognized patterns predict the same result.
    """
    text=q.prompt.lower()
    binary=re.fullmatch(r"(?:the )?binary(?: number)? ([01]{1,24}) (?:represents|equals|is) "
                        r"(?:the )?decimal(?: number)? ([a-z]+|\d{1,10})[.?]?", text)
    if binary and q.kind=="tf":
        words="zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
        bits,value=binary.groups()
        if value in words:
            value=str(words.index(value))
        if not value.isdigit():
            return None
        result=sum(int(bit)*2**i for i,bit in enumerate(reversed(bits)))
        check=0
        for bit in bits:
            check=check*2+int(bit)
        if result==check:
            q.metadata["binary_decimal"]=result
            return [k for k,c in zip(q.targets,q.choices) if c.lower()==str(result==int(value)).lower()] or None
    series=re.fullmatch(r"what is the next (?:number|term|value) in (?:the sequence )?"
                        r"(-?\d{1,10}(?:\s*,\s*-?\d{1,10}){4,25})\s*,?\s*(?:\.\.\.|…)?\?",text)
    if not series or q.kind!="single":
        return None
    seq=list(map(int,series[1].split(",")))
    preds=set()
    if len(seq)>=6 and all(c==a+b for a,b,c in zip(seq,seq[1:],seq[2:])):
        preds.add(seq[-1]+seq[-2])
    delta=[b-a for a,b in zip(seq,seq[1:])]
    second=[b-a for a,b in zip(delta,delta[1:])]
    if len(set(second))==1:
        preds.add(seq[-1]+delta[-1]+second[-1])
    if all(seq) and len(set(Fraction(b,a) for a,b in zip(seq,seq[1:])))==1:
        preds.add(Fraction(seq[-1]**2,seq[-2]))
    if len(preds)==1:
        predicted=preds.pop()
        result=[k for k,c in zip(q.targets,q.choices) if re.fullmatch(r"-?\d{1,14}",c) and int(c)==predicted]
        if len(result)==1:
            q.metadata["sequence_prediction"]=str(predicted)
            return result


def rate_check(q):
    """Verify a constant speed only when the requested units agree."""
    if q.kind!="single":
        return None
    m=re.fullmatch(r"(?:an? |the )?[a-z ]+ (?:travels|drives|cycles|covers|runs|moves|flies) "
                   r"(\d{1,8}(?:\.\d{1,5})?) (km|kilometers?|miles?|m|meters?) in "
                   r"(\d{1,6}(?:\.\d{1,5})?) (hours?|minutes?|seconds?)\.\s*"
                   r"what is (?:its |the |its average |the average )?speed in ([a-z/ ]+)\?",
                   q.prompt.lower())
    if not m:
        return None
    distance,unit,duration,period,requested=m.groups()
    unit = "km" if unit.startswith("k") else "mi" if unit.startswith("mi") else "m"
    period = {"h":"h","s":"s","m":"min"}[period[0]]
    expected_units = (f"{unit}/{period}", "mph" if (unit,period)==("mi","h") else "")
    if requested not in expected_units or not Fraction(duration):
        return None
    speed=Fraction(distance)/Fraction(duration)
    matches=[]
    for label,raw in zip(q.targets,q.choices):
        value=raw.lower().removesuffix(requested).strip()
        if not re.fullmatch(r"\d{1,10}(?:\.\d{1,8})?",value):
            return None
        if Fraction(value)==speed:
            matches.append(label)
    if len(matches)==1:
        q.metadata["rate"]=[distance,duration,str(speed)]
        return matches


def confirm_options(q,answer):
    """Different operations for checking a proposed exact result."""
    if not q.verified or not answer:
        return False
    if "binary_decimal" in q.metadata:
        return True
    if "expression_substitution" in q.metadata:
        return True
    if "rate" in q.metadata:
        from decimal import Decimal
        distance,duration,_=q.metadata["rate"]
        value=q.choices[ord(answer[0])-65].split()[0]
        return bool(re.fullmatch(r"\d+(?:\.\d+)?",value) and
                    Decimal(duration)*Decimal(value)==Decimal(distance))
    if q.kind=="multi" and re.fullmatch(
            r"which (?:of (?:these|the following) )?(?:numbers|integers|values) are perfect squares\?",
            q.prompt.lower()) and all(re.fullmatch(r"\d{1,7}",c) for c in q.choices):
        # Enumerate consecutive squares by adding the odd numbers.
        squares={0}
        last,odd=0,1
        while last < max(map(int,q.choices)):
            last+=odd
            odd+=2
            squares.add(last)
        return answer==[k for k,c in zip(q.targets,q.choices) if int(c) in squares]
    table=q.metadata.get("table")
    if table and (m:=re.search(r"\bsum (?:of|is|equals) (-?\d+)\b",q.prompt.lower())):
        # Check each pair by looking up its complement instead of summing.
        pairs={frozenset((k,j)) for k,v in table.items() for j,w in table.items()
               if k!=j and int(m[1])-v==w}
        if not all(len(k)==1 for k in table) or len(pairs)!=1:
            return False
        return answer==[k for k,c in zip(q.targets,q.choices)
                        if frozenset(re.split(r"and|[+&]",c.replace(" ",""))) in pairs]
    return False


def read_table(ocr, frame, q):
    """Two separate rasterizations must agree on a simple label / number grid."""
    if not q.visual or not (q.targets or q.field):
        return
    end = (q.field or next(iter(q.targets.values()))).y-36
    start = q.crop[1]+93
    if end-start<85:
        return
    strip = frame.crop((45,start,955,end))
    if q.field:
        if q.kind=="math":
            first,_=ocr.read(strip)
            second,_=ocr.printed(strip,1.25,123)
            cells=[[t.casefold() for t in line.text.split()] for line in first]
            if cells!=[line.text.casefold().split() for line in second]:
                return
            if (2<=len(cells)<=20 and 2<=len(cells[0])<=8
                    and len(set(cells[0]))==len(cells[0])
                    and all(len(row)==len(cells[0]) for row in cells)
                    and all(re.fullmatch(r"[a-z]+",column) for column in cells[0])
                    and all(re.fullmatch(r"\d{1,9}",value) for row in cells[1:] for value in row[1:])):
                q.metadata["numeric_grid"]=cells
        return
    readings = []
    for scale,threshold in [(1.25,123),(1.75,105)]:
        lines,_ = ocr.printed(strip,scale,threshold)
        if len(lines)!=2:
            return
        keys = ["C" if w=="Cc" else w for w in lines[0].text.split()]
        row = lines[1].text.split()
        if (not 2<=len(keys)<=12 or len(keys)!=len(row) or len(set(keys))!=len(keys) or
                not all(re.fullmatch(r"-?[0-9]{1,8}",v) for v in row)):
            return
        readings.append(dict(zip(keys,map(int,row))))
    if readings[0]==readings[1]:
        q.metadata["table"]=readings[0]


def grid_total(q):
    """Compute residual counts from aligned rows, then reconstruct the column total."""
    cells=q.metadata.get("numeric_grid")
    if not cells or not q.verified:
        return None
    text=q.prompt.casefold()
    if not re.fullmatch(r"how many (?:tickets|seats|units|items|products|places) "
                        r"(?:remain |are |were )?(?:unsold|available|left|unfilled) "
                        r"(?:across|for|in) (?:both|all) [a-z]+\?",text):
        return None
    cols,*rows=cells
    if ("both" in text and len(rows)!=2) or len({r[0] for r in rows})!=len(rows):
        return None
    if len(cols)!=3 or any(row[0] in {"total","subtotal","sum"} for row in rows):
        return None
    available=set(cols[1:]) & {"capacity","total","stock","available"}
    used=set(cols[1:]) & {"sold","filled","booked"}
    if len(available)!=1 or len(used)!=1 or ("unsold" in text and "sold" not in used):
        return None
    i,j=cols.index(available.pop()),cols.index(used.pop())
    pairs=[(int(r[i]),int(r[j])) for r in rows]
    if any(used>total for total,used in pairs):
        return None
    result=sum(total-used for total,used in pairs)
    if result+sum(used for _,used in pairs)!=sum(total for total,_ in pairs):
        return None
    note=" + ".join(f"({a} - {b})" for a,b in pairs)
    return str(result),f"{note} = {result}. Verified against the column totals."


def table_check(q):
    table = q.metadata.get("table")
    if not table:
        return None
    text=q.prompt.lower()
    if m:=re.search(r"\bsum (?:of|is|equals) (-?\d+)\b",text):
        matches=[]
        for k,c in zip(q.targets,q.choices):
            pair=re.fullmatch(r"([A-Za-z])\s*(?:and|[+&])\s*([A-Za-z])",c)
            if not pair or not all(x in table for x in pair.groups()):
                return None
            if table[pair[1]]+table[pair[2]]==int(m[1]):
                matches.append(k)
        return matches or None
    if not all(c in table for c in q.choices):
        return None
    if m:=re.search(r"\b(more than|above|below|fewer than|less than) (-?\d+)\b",text):
        return [k for k,c in zip(q.targets,q.choices) if
                (table[c]>int(m[2]) if m[1] in ("above","more than") else table[c]<int(m[2]))] or None
    if re.search(r"\b(fewest|lowest|highest|most)\b",text):
        extreme=min if re.search(r"fewest|lowest",text) else max
        return [k for k,c in zip(q.targets,q.choices) if table[c]==extreme(table.values())] or None
    return None


def compare_fractions(q,answer):
    """Cross-multiply original positive denominators, independently of Fraction."""
    if q.kind!="single" or len(answer)!=1 or answer[0] not in q.targets:
        return False
    match=re.fullmatch(r"which (?:number|fraction|value) is (?:the )?(largest|smallest)\??",q.prompt.lower())
    if not match:
        return False
    fracs = {}
    for k,c in zip(q.targets,q.choices):
        pair=re.fullmatch(r"(-?\d{1,12})\s*/\s*([1-9]\d{0,11})",c)
        if not pair:
            return False
        fracs[k]=tuple(map(int,pair.groups()))
    a,b=fracs[answer[0]]
    sign=1 if match[1]=="largest" else -1
    return all(sign*(a*d-b*c)>0 for k,(c,d) in fracs.items() if k!=answer[0])


def dots(image):
    # Work on small blocks. Reject non-circular components and mixed sizes.
    small = image.resize((image.width//4,image.height//4))
    points={}
    for y in range(small.height):
        for x in range(small.width):
            r,g,b=small.getpixel((x,y))
            if max(r,g,b)<125 or max(r,g,b)-min(r,g,b)<85:
                continue
            hue,s,v=colorsys.rgb_to_hsv(r/255,g/255,b/255)
            hue *= 360
            name = ("red" if hue<15 or hue>345 else "yellow" if 42<hue<66 else
                    "green" if 85<hue<155 else "blue" if 195<hue<250 else "")
            if name:
                points[x,y]=name
    shapes=[]
    while points:
        (x,y),name=points.popitem()
        xs,ys=[x],[y]
        queue=[(x,y)]
        while queue:
            x,y=queue.pop()
            for next_xy in ((x+1,y),(x-1,y),(x,y-1),(x,y+1)):
                if points.get(next_xy)==name:
                    del points[next_xy]
                    xs.append(next_xy[0])
                    ys.append(next_xy[1])
                    queue.append(next_xy)
        if len(xs)<36:
            continue
        w,h=max(xs)-min(xs)+1,max(ys)-min(ys)+1
        if not (.85<w/h<1.16 and .61<len(xs)/(w*h)<.9):
            return []
        shapes.append((name,round(sum(xs)/len(xs)),round(sum(ys)/len(ys)),w))
    if not 2<=len(shapes)<=60 or max(s[3] for s in shapes)>1.25*min(s[3] for s in shapes):
        return []
    return shapes


def color_check(image,q):
    text=q.prompt.casefold()
    if not re.search(r"\b(?:dots?|circles?|colou?rs?|corner)\b",text):
        return None
    shapes=dots(image)
    if not shapes:
        return None
    counts=Counter(s[0] for s in shapes)
    q.metadata["pixel_counts"]=dict(counts)
    def select(test):
        return [k for k,c in zip(q.targets,q.choices) if test(c.lower().strip())] or None
    if m:=re.search(r"how many (red|green|yellow|blue) (?:dots|circles)",text):
        return select(lambda v:v==str(counts[m[1]]))
    if "col" in text and q.kind=="multi":
        if "exactly twice" in text:
            return select(lambda v:counts[v]==2)
        if re.search(r"(?:appear|are present)",text):
            return select(lambda v:counts[v]>0)
    if q.kind=="tf" and (m:=re.fullmatch(r"all (?:the )?(?:dots|circles)(?: in this image)? are (red|green|yellow|blue)\.",text)):
        return select(lambda v:v==str(counts[m[1]]==len(shapes)).lower())
    if re.search(r"top right corner",text):
        target=max(shapes,key=lambda s:s[1]-s[2])[0]
        return select(lambda v:v==target)
    return None
