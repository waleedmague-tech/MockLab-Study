"""Corpus-only retrieval. The ranker has no question bank, labels or test IDs."""
from collections import Counter, defaultdict, OrderedDict
from contextlib import closing
from dataclasses import dataclass
import io
import math
import re
import sqlite3
from threading import Lock
import numpy as np
from PIL import Image

from library import DB, Encoder, canonical

STOP=set("""a an and or in at on by to is the these this their of for from with what which when how
why does do did who are that where in as they for be has have it was into if can how its one than
following describes refers called term example chapter according most best likely would about type
may such two between means fits identifies main uses use""".split())


def tokens(text):
    text=canonical(text).lower()
    words=re.findall(r"[a-z0-9]+",text)
    result=[]
    for w in words:
        if len(w)<2 or w in STOP:
            continue
        if len(w)>4 and w.endswith("ies"):
            w=w[:-3]+"y"
        elif len(w)>3 and w.endswith("s") and not w.endswith(("ss","is","us")):
            w=w[:-1]
        result.append(w)
    return result


def layout(raw):
    """Preserve list boundaries, two-level outlines and aligned PDF columns."""
    lines=[]
    grid=[]
    for raw_line in raw.splitlines():
        line=canonical(raw_line)
        if not line:
            continue
        cells=[canonical(c) for c in re.split(r" {3,}",raw_line.strip()) if canonical(c)]
        if len(cells)>=3:
            lines.append(" | ".join(cells))
            grid.append(cells)
        else:
            if re.match(r"^\s{2,}[\ue000-\uf8ff]",raw_line):
                line="    - "+line
            lines.append(line)
    # Repeat row and column labels to make small rectangular comparisons explicit.
    if 3<=len(grid)<=7 and all(len(c)==len(grid[0])<=5 for c in grid):
        lines.extend(f"{row[0]} / {grid[0][j]} = {row[j]}"
                     for row in grid[1:] for j in range(1,len(row)))
    for i,line in enumerate(lines):
        count=re.search(r"\b(three|four|five|six|seven|eight|\d+) (?:major )?(?:steps|stages|phases)\b",line,re.I)
        if count:
            n={"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8}.get(count[1].lower(),count[1])
            if str(len(lines)-i-1)==str(n):
                for j in range(i+1,len(lines)):
                    lines[j]=f"{j-i}. {lines[j]}"
                break
    return "\n".join(lines)


def _anchor(text, weights):
    """Find a cluster of distinct search terms in the winning passage."""
    points=[]
    for match in re.finditer(r"[A-Za-z0-9]+",text):
        words=tokens(match[0])
        if words and words[0] in weights:
            points.append((match.start(),words[0]))
    best=(-1.,-1.,0)
    for position,term in points:
        nearby={word for offset,word in points if abs(position-offset)<=90}
        best=max(best,(math.fsum(weights[w] for w in nearby),weights[term],-position))
    return -best[2]


def _window(text,anchor,budget):
    """Keep context before the evidence and as much of the next sentence as fits."""
    if len(text)<=budget:
        return text
    start=max(0,min(anchor-min(120,budget//3),len(text)-budget))
    if start and not text[start-1].isspace():
        boundary=re.search(r"\s",text[start:anchor])
        if boundary:
            start+=boundary.end()
    return text[start:start+budget].strip()


def _definition_rows(raw):
    """Recover named rows before OCR is flattened and split into passages."""
    rows=[]
    for line in raw.splitlines():
        line=canonical(line)
        start=re.match(r"([A-Za-z][A-Za-z0-9 /&'-]{1,44}?)\s*[—–]\s*\S",line)
        if start:
            rows.append([start[1].strip(),line])
        elif rows and line:
            rows[-1][1]+=" "+line
    return rows if len(rows)>=2 else []


def _definition_context(rows,prompt,choices,weights,original):
    """Keep a term and its definition together even across a passage boundary."""
    def weight(pair):
        term,body=pair
        query_match=bool(re.search(r"(?<!\w)"+re.escape(term)+r"(?!\w)",prompt,re.I))
        option_match=any(term.casefold()==c.casefold() for c in choices)
        overlap=math.fsum(weights.get(w,0) for w in set(tokens(body)))
        return query_match,overlap,option_match
    ranked=sorted(rows,key=weight,reverse=True)
    if not ranked or not weight(ranked[0])[0]:
        return original
    selected=[]
    remaining=1350
    for pair in ranked:
        named,overlap,option=weight(pair)
        row=pair[1]
        if not (named or option or overlap) or len(row)+1>remaining:
            continue
        selected.append(row)
        remaining-=len(row)+1
    return "\n".join(selected) if selected and selected[0]==ranked[0][1] else original


def _excerpt(hit,rank,native,tables,weights):
    # Preserve the scored passage and its kind. A different table, OCR result or
    # the beginning of a long page must not displace it in the model's excerpt.
    if hit.kind=="table":
        table=next((t for t in tables if hit.text in t),hit.text)
        if len(table)<=1900:
            return table
        pos=table.index(hit.text)+_anchor(hit.text,weights)
        row=table.rfind("\n",0,pos)+1
        header=table.partition("\n")[0]
        prefix=header+"\n" if row and len(header)<300 else ""
        if pos-row>200:
            return prefix+_window(table[row:],pos-row,1900-len(prefix))
        return prefix+table[row:row+1900-len(prefix)].rstrip()

    budget=1350 if rank==0 else 410
    text=hit.text
    if hit.kind=="text" and native and len(native)<=budget:
        # Layout may add list numbers or column dividers. Require the original
        # words in order, including short terms, signs and numbers.
        plain=re.sub(r"(?m)^\s*(?:\d+\. |-[ \t]+)","",native).replace(" | "," ")
        if canonical(text) in canonical(native) or canonical(text) in canonical(plain):
            text=native
    if len(text)>budget:
        return _window(text,_anchor(text,weights),budget)
    extras=[native] if hit.kind=="ocr" else list(tables) if hit.kind=="text" else []
    for extra in extras:
        if extra and extra not in text and len(text)+1+len(extra)<=budget:
            text+="\n"+extra
    return text


@dataclass
class Hit:
    file: str
    page: int
    kind: str
    text: str
    score: float
    similarity: float
    visual: bool
    image_index: int | None = None

    def ref(self):
        return {"file":self.file,"page":self.page,"kind":self.kind,"image_index":self.image_index,
                "rank_score":round(self.score,4),"similarity":round(self.similarity,4)}

    def image(self):
        with closing(sqlite3.connect(DB)) as db:
            row=db.execute("select jpg from pictures where name=? and page=? and (? is null or idx=?) "
                           "order by length(jpg) desc limit 1",
                           (self.file,self.page,self.image_index,self.image_index)).fetchone()
        return Image.open(io.BytesIO(row[0])).convert("RGB") if row else None


class Search:
    _cache_limit = 24

    def __init__(self):
        self.images=None
        self._prefetched=OrderedDict()
        self._cache_lock=Lock()
        with closing(sqlite3.connect(DB)) as db:
            self.pages=db.execute("""select p.name,p.page,p.kind,p.body,p.embedding,g.visual
                 from passages p join pages g on g.name=p.name and g.page=p.page order by p.name,p.page""").fetchall()
            import json
            self.native={}
            self.tables={}
            self.glossaries={}
            for name,page,raw,tables,ocr in db.execute("select name,page,original,tables,ocr from pages"):
                self.tables[name,page]=json.loads(tables)
                self.native[name,page]=(layout(raw),"\n".join(self.tables[name,page]))
                if ocr:
                    rows=_definition_rows(ocr)
                    if rows:
                        self.glossaries[name,page]=rows
        if not self.pages:
            raise RuntimeError("Add PDF or PPTX study files to Sources, then update the index.")
        self.encoder=Encoder()
        self.matrix=np.stack([np.frombuffer(r[4],dtype="<f4") for r in self.pages])
        bags=[tokens(row[3]) for row in self.pages]
        self.lex=defaultdict(list)
        df=Counter()
        for i,bag in enumerate(bags):
            counts=Counter(bag)
            counts.update(zip(bag,bag[1:]))
            df.update(counts.keys())
            for w,n in counts.items():
                self.lex[w].append((i,2.25*n/(n+1.25*(.4+.6*len(bag)/50))))
        self.idf={w:math.log(1+(len(bags)-v+.5)/(v+.5)) for w,v in df.items()}

    def bm25(self,text):
        words=tokens(text)
        scores=np.zeros(len(self.pages))
        for w in set(words)|set(zip(words,words[1:])):
            factor=self.idf.get(w,0)*(.9 if isinstance(w,tuple) else 1)
            for i,val in self.lex.get(w,()):
                scores[i]+=factor*val
        return scores

    def prefetch(self,prompts):
        """Warm the last 24 distinct prompt rows in this session. Return the number computed."""
        recent=OrderedDict()
        for prompt in ([prompts] if isinstance(prompts,str) else prompts):
            key=canonical(prompt).casefold()
            if not key:
                continue
            recent[key]=prompt
            recent.move_to_end(key)
            if len(recent)>self._cache_limit:
                recent.popitem(last=False)
        with self._cache_lock:
            rows={k:self._prefetched[k] for k in recent if k in self._prefetched}
        missing=[k for k in recent if k not in rows]
        if missing:
            dense=self.encoder.encode([recent[k] for k in missing])@self.matrix.T
            for key,row in zip(missing,dense):
                # Avoid retaining a whole batch through one surviving numpy view.
                rows[key]=(row.copy(),self.bm25(recent[key]))
        with self._cache_lock:
            for key in recent:
                self._prefetched[key]=rows[key]
                self._prefetched.move_to_end(key)
                if len(self._prefetched)>self._cache_limit:
                    self._prefetched.popitem(last=False)
        return len(missing)

    def search(self,prompt,choices,limit=None,visual=None):
        """Default to six hits plus optional cross-file evidence. Explicit limits are strict."""
        diversify=limit is None
        if diversify:
            limit=6
        if limit<=0:
            return []
        key=canonical(prompt).casefold()
        with self._cache_lock:
            cached=self._prefetched.get(key)
            if cached is not None:
                self._prefetched.move_to_end(key)
        pairs=[prompt+" "+c for c in choices]
        if cached is None:
            dense=self.encoder.encode([prompt]+pairs)@self.matrix.T
            base,best=dense[0],dense.max(axis=0)
            lexical=self.bm25(prompt)
        else:
            base,lexical=cached
            best=base
            if pairs:
                dense=self.encoder.encode(pairs)@self.matrix.T
                best=np.maximum(base,dense.max(axis=0))
        coverage=np.zeros_like(lexical)
        if choices:
            coverage=np.max([self.bm25(choice) for choice in choices],axis=0)
        sim=.66*base+.34*best
        lex=lexical+.37*coverage
        combined=.55*sim+.45*lex/max(lex.max(),10)
        # Prefer native text over near-identical page OCR.
        candidates={}
        for i,score in enumerate(combined):
            name,page,kind,body,_,is_visual=self.pages[i]
            if kind=="ocr":
                score-=.045
            key=(name,page)
            if key not in candidates or candidates[key].score<score:
                candidates[key]=Hit(name,page,kind,body,float(score),float(sim[i]),bool(is_visual))
        ranked=sorted(candidates.values(),key=lambda h:-h.score)
        keep=ranked[:limit]
        # Add one actual raster for diagram questions, keeping the lexical leaders.
        if visual is not None or re.search(r"\b(chart|diagram|figure|graph|image|pictured|illustration|flowchart)\b",prompt,re.I):
            if self.images is None:
                from vision_index import VisualSearch
                with closing(sqlite3.connect(DB)) as db:
                    self.images=VisualSearch(db)
            matches=self.images.find(prompt,visual)
            if matches:
                (file,page,idx),similarity=matches[0]
                item=candidates.get((file,page),Hit(file,page,"image","[See source image]",similarity,similarity,True))
                item.image_index=idx
                item.visual=True
                # Keep strong textual matches in place. A near-identical image
                # can lead, while a loose visual match supplements the top two.
                slot=0 if visual is not None and similarity>=.75 else 2
                if item in keep:
                    slot=min(slot,keep.index(item))
                    keep.remove(item)
                keep.insert(min(slot,len(keep)),item)
                keep=keep[:limit]
        if diversify and len(keep)==6 and len({h.file for h in keep})==1:
            other=next((h for h in ranked if h.file!=keep[0].file),None)
            if other and other.score>0 and other.score>=.5*keep[-1].score:
                keep.append(other)
        weights={w:.5*self.idf.get(w,1.) for choice in choices for w in tokens(choice)}
        weights.update({w:self.idf.get(w,1.) for w in tokens(prompt)})
        for rank,h in enumerate(keep):
            key=(h.file,h.page)
            native=self.native.get(key,("",""))[0]
            h.text=_excerpt(h,rank,native,self.tables.get(key,()),weights)
            if rank==0 and h.kind=="ocr" and key in self.glossaries:
                h.text=_definition_context(self.glossaries[key],prompt,choices,weights,h.text)
        return keep

    def definitions(self,q,hits):
        """Recover overlooked definitions by looking each answer up separately."""
        found=[]
        used={(h.file,h.page) for h in hits}
        for choice in q.choices:
            terms=tokens(choice)
            if not terms or len(terms)>9 or not re.search(r"[a-zA-Z]",choice):
                continue
            matches=[]
            pairs=[]
            # Accommodate comparative and superlative forms within a short phrase.
            def stems(s):
                return re.sub(r"\b([a-z]{4,}?)(?:est|er)\b",r"\1",s.casefold())
            words=re.findall(r"\b[a-z]{3,}\b",stems(choice))
            phrases=[a+" "+b for a,b in zip(words,words[1:]) if a not in STOP and b not in STOP]
            for key,(text,table) in self.native.items():
                if key in used:
                    continue
                body=(table+"\n"+text) if table else text
                match=re.search(r"(?<!\w)"+re.escape(choice)+r"(?!\w)",body,re.I)
                location=match.start() if match else -1
                if location<0:
                    if phrases:
                        plain=stems(body)
                        for phrase in phrases:
                            where=re.search(r"(?<!\w)"+re.escape(phrase)+r"(?!\w)",plain)
                            if where:
                                overlap=len(set(tokens(q.prompt)) & set(tokens(body)))
                                pairs.append((overlap,key,body,where.start()))
                    continue
                suffix=body[location+len(choice):].lstrip()
                score=(3 if suffix.startswith((":", "|","=","–")) else 0)
                score+=len(set(tokens(q.prompt)) & set(tokens(body)))
                matches.append((score,key,body,location))
            if matches or pairs:
                best,key,body,loc=max(matches or pairs)
                used.add(key)
                found.append(Hit(*key,"definition",body[max(0,loc-70):loc+365],float(best),0.,False))
        return found[:4]
