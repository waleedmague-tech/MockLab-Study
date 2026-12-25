"""Run with the installed offline encoder bundle. Never modify the user's index here."""
from contextlib import closing
from io import BytesIO
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pymupdf
from PIL import Image, ImageDraw, ImageOps

import library
import retrieval
import vision_index
from grounded import ground


class LibraryTests(unittest.TestCase):
    def test_cached_figure_matching(self):
        # Synthetic embedded picture, offset within a page and surrounded by unrelated content.
        with tempfile.TemporaryDirectory() as folder, closing(sqlite3.connect(":memory:")) as db:
            library.initialize(db)
            picture=Image.new("RGB",(350,180),"white")
            draw=ImageDraw.Draw(picture)
            draw.rectangle((0,0,349,179),fill="#d7edfc")
            draw.polygon([(45,20),(100,130),(140,50)],fill="navy")
            draw.rectangle((220,45,330,128),fill="#215529")
            png=BytesIO()
            picture.save(png,"PNG")
            path=Path(folder)/"example.pdf"
            with pymupdf.open() as doc:
                page=doc.new_page(width=700,height=400)
                page.insert_image(pymupdf.Rect(290,100,640,280),stream=png.getvalue())
                page.draw_rect(pymupdf.Rect(15,30,200,380),fill=(.2,.3,.1))
                doc.save(str(path))
                jpg=page.get_pixmap().tobytes("jpeg")
            sha=library.digest(path)
            db.execute("insert into docs values(?,?,?,?)",(path.name,sha,library.VERSION,1))
            db.execute("insert into pictures values(?,?,?,?)",(path.name,1,0,jpg))
            db.commit()
            db.execute("pragma query_only=on")
            with patch.object(library,"SOURCES",Path(folder)):
                self.assertEqual(library.picture_regions(path,"wrong hash"),{})
                self.assertEqual(len(library.picture_regions(path,sha)[1]),1)
                lookup=vision_index._PictureMatches(db,[(path.name,1,0)])
            crop=picture.crop((14,7,336,173))
            padded=ImageOps.expand(crop,(50,10,200,60),"white")
            clean=vision_index._tight(padded)
            self.assertEqual(clean.size,crop.size)
            self.assertGreater(lookup.compare(clean)[0],.9)
            self.assertLess(lookup.compare(ImageOps.mirror(clean))[0],.74)
            self.assertEqual(lookup.compare(Image.new("RGB",(150,100),"white"))[0],0)

    def test_cached_picture_keeps_source_index(self):
        with closing(sqlite3.connect(":memory:")) as db:
            library.initialize(db)
            db.execute("insert into docs values(?,?,?,?)",("A.pptx","a",library.VERSION,1))
            keys=[("A.pptx",1,2),("A.pptx",1,0)]
            for i,key in enumerate(keys):
                picture=Image.new("RGB",(220,130),"lightblue")
                ImageDraw.Draw(picture).ellipse((20+100*i,20,100+100*i,110),fill="black")
                jpg=BytesIO()
                picture.save(jpg,"JPEG")
                db.execute("insert into pictures values(?,?,?,?)",(*key,jpg.getvalue()))
            lookup=vision_index._PictureMatches(db,keys)
            scores=lookup.compare(picture)
            self.assertEqual(scores.argmax(),1)
            self.assertGreater(scores[1],.95)

    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder:
            tmp=Path(folder)
            src=tmp/"sources"
            src.mkdir()
            db=tmp/"test.sqlite"
            stop=threading.Event()
            def write(name,body):
                with pymupdf.open() as doc:
                    p=doc.new_page(width=600,height=340)
                    p.insert_text((35,55),body,fontsize=17)
                    p.draw_rect((30,90,220,160),color=(0,0,1))
                    p.insert_text((45,135),"Visual diagram label",fontsize=15)
                    doc.save(str(src/name))
            with patch.multiple(library,HOME=tmp,SOURCES=src,DB=db),patch.object(retrieval,"DB",db):
                write("Study A.pdf","Orchards abc123 produce apples in spring.")
                write("Study B.pdf","Industrial rain gauges measure precipitation.")
                stats=library.update_index(stop)
                self.assertEqual(stats["pages"],2)
                self.assertEqual(stats["image_vectors"],2)
                self.assertEqual(len(stats["rebuilt"]),2)
                self.assertEqual(library.update_index(stop)["rebuilt"],[])
                ranking=retrieval.Search().search("When do orchards produce apples?",[])
                self.assertEqual(ranking[0].file,"Study A.pdf")
                self.assertIsNotNone(ranking[0].image())
                self.assertTrue(any(h.file=="Study B.pdf" for h in ranking))
                (src/"Study A.pdf").unlink()
                write("Study A.pdf","Many tropical fruits ripen in summer.")
                stats=library.update_index(stop)
                self.assertEqual(stats["rebuilt"],["Study A.pdf"])
                with sqlite3.connect(db) as cx:
                    self.assertEqual(cx.execute("select count(*) from passages where body like '%abc123%'").fetchone()[0],0)
                    self.assertGreater(cx.execute("select count(*) from passages where body like '%summer%'").fetchone()[0],0)
                cx.close()
                (src/"Study B.pdf").unlink()
                self.assertEqual(library.update_index(stop)["pages"],1)
                images=retrieval.Search().search("Which diagram label?",[])
                self.assertIsNotNone(images[0].image_index)
                (src/"Study A.pdf").unlink()
                self.assertEqual(library.update_index(stop)["image_vectors"],0)
                with sqlite3.connect(db) as cx:
                    for table in ["pictures","pages","docs","image_vectors","passages"]:
                        self.assertEqual(cx.execute("select count(*) from "+table).fetchone()[0],0)
                cx.close()

    def test_evidence_policy(self):
        hit=retrieval.Hit("Demo.pdf",1,"text","The opt-in model requires consent.",.85,.7,False)
        def evaluate(results):
            q=SimpleNamespace(prompt="Which model requires consent?",choices=["opt-in","opt-out"],
                              targets={"A":None,"B":None},verified=True,kind="single",visual=False,metadata={})
            search=SimpleNamespace(search=lambda *a,**kw:[hit],definitions=lambda *a:[])
            with patch("grounded.answer_pass",side_effect=results), \
                 patch("grounded.solve",return_value=(["B"],"fallback")) as general:
                answer=ground(None,None,q,None,search)
            return answer,q.metadata,general.called
        v,m,used=evaluate([(["A"],1),(["A"],1)])
        self.assertFalse(used)
        self.assertEqual(v[0],["A"])
        self.assertEqual(m["evidence"][0]["passage"],hit.text)
        v,m,used=evaluate([([],0),([],0),([],0)])
        self.assertTrue(used and m["general_fallback"])
        v,m,used=evaluate([(["A"],1),(["B"],1),([],0)])
        self.assertFalse(used)
        self.assertEqual(v[0],[])


if __name__=="__main__":
    unittest.main()
