"""Private page-indexed library. Only PDF and PPTX files under sources are inputs."""
from __future__ import annotations
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import hashlib
import io
import json
import math
import os
from pathlib import Path
import posixpath
import re
import sqlite3
import threading
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image,ImageOps
import numpy as np

from backend import HOME, check, save_json

SOURCES=HOME/"sources"
ENCODER_PATH=HOME/"encoder"
DB=HOME/"evidence.sqlite"
VERSION="v3"
os.environ["HF_HUB_OFFLINE"]="1"
os.environ["TOKENIZERS_PARALLELISM"]="false"


def canonical(text):
    text=unicodedata.normalize("NFKC",text)
    text=re.sub(r"[\ue000-\uf8ff]"," ",text)
    text=re.sub(r"(?i)copyright\s*©[^;\n]{0,20}pearson education,\s*inc\.?", " ",text)
    text=re.sub(r"(?i)\bs\s*l\s*i\s*d\s*e\s*\d+\s*-\s*\d+\b"," ",text)
    text=re.sub(r"(?<=\w)-\s+(?=\w)","-",text)
    text=re.sub(r"[ \t]+([,.?!])",r"\1",text)
    return " ".join(text.split())


def sources():
    SOURCES.mkdir(exist_ok=True)
    return sorted(p for p in SOURCES.iterdir() if p.suffix.lower() in {".pdf",".pptx"} and
                  p.is_file() and not p.is_symlink() and not p.name.startswith("~$"))


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


class Encoder:
    def __init__(self):
        from tokenizers import Tokenizer
        import onnxruntime as rt
        self.tok=Tokenizer.from_file(str(ENCODER_PATH/"tokenizer.json"))
        self.tok.enable_truncation(max_length=256)
        self.tok.enable_padding()
        opts=rt.SessionOptions()
        opts.intra_op_num_threads=3
        opts.inter_op_num_threads=1
        self.net=rt.InferenceSession(str(ENCODER_PATH/"encoder.onnx"),opts,providers=["CPUExecutionProvider"])

    def encode(self,texts):
        batch=self.tok.encode_batch(texts)
        ids=np.asarray([r.ids for r in batch],dtype=np.int64)
        mask=np.asarray([r.attention_mask for r in batch],dtype=np.int64)
        states=self.net.run(None,{"input_ids":ids,"attention_mask":mask,"token_type_ids":np.zeros_like(ids)})[0]
        vec=(states*mask[:,:,None]).sum(axis=1)
        return (vec/np.maximum(np.linalg.norm(vec,axis=1,keepdims=True),1e-9)).astype("<f4")


def records_pdf(path):
    import pymupdf
    with pymupdf.open(str(path)) as doc:
        if doc.needs_pass:
            raise RuntimeError("Protected PDF. Supply an accessible local study copy.")
        for page in doc:
            original=page.get_text("text",sort=True)
            tables=[]
            try:
                for table in page.find_tables().tables:
                    tables.append("\n".join(" | ".join((cell or "").strip() for cell in row)
                                            for row in table.extract()))
            except (RuntimeError,ValueError):
                # The full-page raster remains available to both OCR and vision.
                pass
            scale=1500/max(page.rect.width,page.rect.height)
            pix=page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),colorspace=pymupdf.csRGB,alpha=False)
            im=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
            visual=bool(len(page.get_images())>1 or len(page.get_drawings())>5 or len(original.strip())<100)
            yield original,tables,[im],visual


def picture_regions(path, expected_hash):
    """Relative boxes of substantial PDF figures for optional in-memory matching.

    Only geometry is read. Figure pixels come from the indexed, rendered page,
    preserving labels, masks and clipping. Never follow external image references.
    """
    import pymupdf
    if (path.parent!=SOURCES or path.suffix.lower()!=".pdf" or path.is_symlink()
            or not path.is_file() or digest(path)!=expected_hash):
        return {}
    result={}
    with pymupdf.open(str(path)) as doc:
        for page in doc:
            whole=page.rect
            areas=[]
            for image in page.get_image_info():
                rect=(pymupdf.Rect(image["bbox"])*page.rotation_matrix) & whole
                if (min(image["width"],image["height"])<100 or
                        not .05*whole.get_area() <= rect.get_area() < .95*whole.get_area()):
                    continue
                area=(rect.x0/whole.width,rect.y0/whole.height,rect.x1/whole.width,rect.y1/whole.height)
                if area not in areas:
                    areas.append(area)
            if areas:
                result[page.number+1]=areas
    return result


def xml(doc,name):
    data=doc.read(name)
    if b"<!DOCTYPE" in data:
        raise RuntimeError("Unexpected XML document type.")
    return ET.fromstring(data)


def rels(z,member):
    base,name=posixpath.split(member)
    name=posixpath.join(base,"_rels",name+".rels")
    if name not in z.namelist():
        return {}
    return {r.get("Id"):posixpath.normpath(posixpath.join(base,r.get("Target"))).lstrip("/")
            for r in xml(z,name) if r.get("TargetMode")!="External"}


def records_pptx(path):
    rel="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    a="{http://schemas.openxmlformats.org/drawingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        presentation="ppt/presentation.xml"
        links=rels(z,presentation)
        slides=[links[n.get(rel+"id")] for n in xml(z,presentation).findall(".//{*}sldId")]
        for name in slides:
            s=xml(z,name)
            members=rels(z,name)
            original="\n".join("".join(x.text or "" for x in p.iter(a+"t"))
                                for p in s.iter(a+"p"))
            tables=[]
            for table in s.iter(a+"tbl"):
                tables.append("\n".join(" | ".join("".join(x.text or "" for x in c.iter(a+"t"))
                                      for c in r.iter(a+"tc")) for r in table.iter(a+"tr")))
            images=[]
            for ref in dict.fromkeys(n.get(rel+"embed") for n in s.iter(a+"blip")):
                if not ref or ref not in members:
                    continue
                with Image.open(io.BytesIO(z.read(members[ref]))) as im:
                    im.thumbnail((1600,1600))
                    bg=Image.new("RGB",im.size,"white")
                    bg.paste(im.convert("RGB"),mask=im.convert("RGBA").getchannel("A"))
                    images.append(bg)
            yield original,tables,images,bool(images or tables)


def ocr_image(ocr,im):
    if min(im.size)<16:
        return ""
    scale=min(2,1500/max(im.size))
    lines,_=ocr.read(im,scale)
    return "\n".join(r.text for r in lines)


def chunks(text,limit=850):
    pos=0
    while pos<len(text):
        end=min(pos+limit,len(text))
        if end<len(text):
            split=text.rfind(" ",pos+limit//2,end)
            if split>pos:
                end=split
        yield text[pos:end]
        if end==len(text):
            break
        pos=end-130


def initialize(conn):
    conn.executescript("""
    PRAGMA secure_delete=ON;
    CREATE TABLE IF NOT EXISTS docs(name TEXT PRIMARY KEY, sha TEXT, version TEXT, pages INTEGER);
    CREATE TABLE IF NOT EXISTS pages(name TEXT, page INTEGER, original TEXT, tables TEXT, ocr TEXT,
                                    visual INTEGER, PRIMARY KEY(name,page));
    CREATE TABLE IF NOT EXISTS pictures(name TEXT,page INTEGER,idx INTEGER,jpg BLOB);
    CREATE TABLE IF NOT EXISTS image_vectors(name TEXT,page INTEGER,idx INTEGER,embedding BLOB,
                                            primary key(name,page,idx));
    CREATE TABLE IF NOT EXISTS passages(name TEXT,page INTEGER,kind TEXT,body TEXT,embedding BLOB);
    CREATE INDEX IF NOT EXISTS pix ON pictures(name,page);
    """)


def _write_document(db, path, encoder, ocr, stop, progress):
    extract=records_pdf if path.suffix.lower()==".pdf" else records_pptx
    batch=[]
    def write_batch():
        if not batch:
            return
        vecs=encoder.encode([item[3] for item in batch])
        db.executemany("insert into passages values(?,?,?,?,?)",
                       [(*item,vec.tobytes()) for item,vec in zip(batch,vecs)])
        batch.clear()
    page=0
    for page,(raw,tables,images,visual) in enumerate(extract(path),1):
        check(stop)
        if page==1 or page%5==0:
            progress(page)
        ocr_text=[]
        for i,im in enumerate(images):
            check(stop)
            ocr_text.append(ocr_image(ocr,im))
            b=io.BytesIO()
            im.save(b,"JPEG",quality=91)
            db.execute("insert into pictures values(?,?,?,?)",(path.name,page,i,b.getvalue()))
        text=canonical(raw)
        raster="\n".join(ocr_text)
        db.execute("insert into pages values(?,?,?,?,?,?)",
                   (path.name,page,raw,json.dumps(tables,ensure_ascii=False),raster,int(visual)))
        sections=[("text",text)]
        sections.extend(("table",tab) for tab in tables if tab)
        if raster:
            present=set(re.findall(r"\w+",text.lower()))
            extra=set(re.findall(r"\w+",canonical(raster).lower()))-present
            if visual or len(extra)>=4 or len(text)<60:
                sections.append(("ocr",canonical(raster)))
        if not any(v.strip() for k,v in sections) and images:
            sections.append(("image","[See source image]"))
        for kind,section in sections:
            for chunk in chunks(section):
                if chunk.strip():
                    batch.append((path.name,page,kind,chunk))
                    if len(batch)>=10:
                        write_batch()
    write_batch()
    if page==0:
        raise RuntimeError("A document was empty. Retry the update.")
    return page


def _source_hashes(stop):
    hashes={}
    for path in sources():
        check(stop)
        hashes[path.name]=digest(path)
    return hashes


def update_index(stop,emit=lambda *args:None):
    from screen import OCR
    check(stop)
    encoder=ocr=None
    updated=[]
    # Use explicit SQL transaction boundaries. With Python 3.12 autocommit=True,
    # a nested "with db" in build_vectors cannot commit this transaction early.
    # Closing an uncommitted SQLite connection rolls back every pending change.
    with closing(sqlite3.connect(DB,timeout=30,autocommit=True)) as db:
        initialize(db)
        db.execute("BEGIN IMMEDIATE")
        old={name:(sha,version) for name,sha,version in db.execute("select name,sha,version from docs")}
        hashes=_source_hashes(stop)
        for name in old:
            if old[name]!=(hashes.get(name),VERSION):
                check(stop)
                for relation in ("docs","pages","pictures","passages","image_vectors"):
                    db.execute("delete from "+relation+" where name=?",(name,))
        try:
            for idx,(name,sha) in enumerate(hashes.items()):
                check(stop)
                if old.get(name)==(sha,VERSION):
                    continue
                if not encoder:
                    encoder=Encoder()
                    ocr=OCR()
                def progress(page):
                    emit(f"Indexing document {idx+1} of {len(hashes)}   •   Page {page}",idx,len(hashes))
                pages=_write_document(db,SOURCES/name,encoder,ocr,stop,progress)
                db.execute("insert into docs values(?,?,?,?)",(name,sha,VERSION,pages))
                updated.append(name)
        finally:
            if ocr:
                ocr.pool.shutdown()
                ocr.tess.End()
        result={"files":[{"file":n,"sha256":s,"pages":k} for n,s,k in db.execute(
            "select name,sha,pages from docs order by name")],"rebuilt":updated}
        for k,stmt in {"pages":"select count(*) from pages","images":"select count(*) from pictures",
                       "visual_pages":"select count(*) from pages where visual=1",
                       "table_pages":"select count(*) from pages where tables!='[]'",
                       "ocr_pages":"select count(*) from pages where ocr!=''",
                       "passages":"select count(*) from passages"}.items():
            result[k]=db.execute(stmt).fetchone()[0]
        from vision_index import build_vectors
        result["image_vectors"]=build_vectors(db,stop,emit)
        check(stop)
        # Verify all inputs after potentially lengthy OCR and image embedding.
        if hashes!=_source_hashes(stop):
            raise RuntimeError("Study files changed during indexing. Retry the update.")
        check(stop)
        db.execute("COMMIT")
        save_json(HOME/"library.json",result)
        return result


if __name__=="__main__":
    print(update_index(threading.Event(),print))
