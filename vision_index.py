"""Image vectors live alongside cached page rasters. No remote model loader."""
from io import BytesIO
from contextlib import closing
from pathlib import Path
import sqlite3
from PIL import Image,ImageChops,ImageOps
import numpy as np
from backend import HOME,check

FOLDER=HOME/"clip"


def net(mode):
    import onnxruntime as ort
    settings=ort.SessionOptions()
    settings.intra_op_num_threads=3
    settings.inter_op_num_threads=1
    return ort.InferenceSession(str(FOLDER/(mode+"_model_quantized.onnx")),settings,
                                providers=["CPUExecutionProvider"])


def normal(row):
    return (row/max(1e-8,np.linalg.norm(row))).astype("<f4")


def pixels(im):
    square=ImageOps.fit(im.convert("RGB"),(224,224),Image.Resampling.BICUBIC)
    v=np.asarray(square,dtype=np.float32)/255.
    v=(v-np.array([.48145466,.4578275,.40821073],np.float32))/np.array(
        [.26862954,.26130258,.27577711],np.float32)
    return np.ascontiguousarray(v.transpose(2,0,1)[None])


def _tight(im):
    """Remove near-white margins without trimming a dark or colored background."""
    r,g,b=im.convert("RGB").split()
    mask=ImageChops.darker(ImageChops.darker(r,g),b).point(lambda p: 255 if p<225 else 0)
    box=mask.getbbox()
    if not box or min(box[2]-box[0],box[3]-box[1])<18:
        return im
    return im.crop(box) if box!=(0,0,*im.size) else im


def _signature(im):
    # Centered thumbnail correlation complements CLIP's square center crop.
    if min(im.size)<18:
        return None
    values=np.asarray(im.convert("L").resize((40,40),Image.Resampling.BILINEAR),
                      dtype=np.float32).ravel()
    if values.std()<6:
        return None
    return normal(values-values.mean())


class _PictureMatches:
    """Session-local thumbnail lookup, mapped back to existing cached picture IDs."""
    def __init__(self,db,keys):
        from library import SOURCES,picture_regions
        positions={key:pos for pos,key in enumerate(keys)}
        rows=[]
        indices=[]
        aspects=[]

        def add(image,pos):
            tight=_tight(image)
            views=[tight]
            if tight is not image:
                views.append(image)
            for inset in (.04,.08):
                w,h=tight.size
                dx,dy=round(inset*w),round(inset*h)
                views.append(tight.crop((dx,dy,w-dx,h-dy)))
            for view in views:
                row=_signature(view)
                if row is not None:
                    rows.append(row)
                    indices.append(pos)
                    aspects.append(view.width/view.height)

        for name,sha in db.execute("select name,sha from docs order by name"):
            try:
                boxes=picture_regions(SOURCES/name,sha) if name.lower().endswith(".pdf") else {}
            except (OSError,ValueError,RuntimeError):
                # Removed or changed source. Cached pictures are still usable.
                boxes={}
            for page,idx,jpg in db.execute("select page,idx,jpg from pictures where name=?",(name,)):
                pos=positions.get((name,page,idx))
                if pos is None:
                    continue
                with Image.open(BytesIO(jpg)) as image:
                    image.draft("RGB",(260,260))
                    add(image,pos)
                    for left,top,right,bottom in boxes.get(page,()):
                        w,h=image.size
                        add(image.crop((round(left*w),round(top*h),round(right*w),round(bottom*h))),pos)
        self.indices=np.array(indices,dtype=np.intp)
        self.aspects=np.array(aspects,dtype=np.float32)
        self.rows=np.stack(rows) if rows else None
        self.count=len(keys)

    def compare(self,image):
        best=np.zeros(self.count,np.float32)
        if self.rows is not None:
            query=_signature(image)
            if query is not None:
                ratio=self.aspects/(image.width/image.height)
                scores=self.rows@query
                scores[(ratio<.75)|(ratio>1.33)]=0
                np.maximum.at(best,self.indices,scores)
        return best


def build_vectors(db,stop,emit):
    clause="""from pictures p left join image_vectors i
              on p.name=i.name and p.page=i.page and p.idx=i.idx where i.idx is null"""
    total=db.execute("select count(*) "+clause).fetchone()[0]
    if total:
        model=net("vision")
        with db:
            for i,(name,page,idx,jpg) in enumerate(db.execute("select p.name,p.page,p.idx,p.jpg "+clause)):
                check(stop)
                if i%10==0:
                    emit(f"Reading visual {i+1} of {total}",i,total)
                with Image.open(BytesIO(jpg)) as im:
                    embedding=normal(model.run(None,{"pixel_values":pixels(im)})[0][0])
                db.execute("insert or replace into image_vectors values(?,?,?,?)",
                           (name,page,idx,embedding.tobytes()))
    return db.execute("select count(*) from image_vectors").fetchone()[0]


class VisualSearch:
    def __init__(self,db):
        from tokenizers import Tokenizer
        self.text=net("text")
        self.vision=None
        self._pictures=None
        self._path=db.execute("pragma database_list").fetchone()[2]
        self.tok=Tokenizer.from_file(str(FOLDER/"tokenizer.json"))
        self.tok.enable_truncation(max_length=77)
        self.tok.no_padding()
        data=db.execute("select name,page,idx,embedding from image_vectors order by name,page,idx").fetchall()
        self.keys=[row[:3] for row in data]
        self.matrix=np.stack([np.frombuffer(row[3],dtype="<f4") for row in data]) if data else None

    def find(self,prompt,im=None):
        if self.matrix is None:
            return []
        ids=np.array([self.tok.encode(prompt).ids],np.int64)
        v=normal(self.text.run(None,{"input_ids":ids})[0][0])
        scores=self.matrix@v
        if im:
            if self.vision is None:
                self.vision=net("vision")
            query=_tight(im)
            image=normal(self.vision.run(None,{"pixel_values":pixels(query)})[0][0])
            scores=.55*scores+.45*(self.matrix@image)
            # Never modify cached vectors or the index. Open a transient read-only
            # connection only for the first actual image query in this session.
            if self._pictures is None and self._path:
                uri=Path(self._path).as_uri()+"?mode=ro"
                with closing(sqlite3.connect(uri,uri=True)) as db:
                    self._pictures=_PictureMatches(db,self.keys)
            if self._pictures is not None:
                likeness=self._pictures.compare(query)
                # Weak or aspect-incompatible comparisons must not affect CLIP.
                weight=np.clip((likeness-.74)*3.5,0,.85)
                scores=scores+weight*np.maximum(0,likeness-scores)
        return [(self.keys[i],float(scores[i])) for i in scores.argsort()[::-1][:5]]
