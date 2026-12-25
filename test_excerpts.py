"""Isolated retrieval checks using a generated in-memory index and fixed vector scores."""
import json
import sqlite3
import unittest
from unittest.mock import Mock, patch

import numpy as np

import library
import retrieval


def _search(rows):
    db=sqlite3.connect(":memory:")
    library.initialize(db)
    for page,(file,kind,body,raw,tables,score) in enumerate(rows,1):
        db.execute("insert into pages values(?,?,?,?,?,?)",(file,page,raw,json.dumps(tables),"",0))
        db.execute("insert into passages values(?,?,?,?,?)",
                   (file,page,kind,body,np.array([score],dtype="<f4").tobytes()))
    model=Mock()
    model.encode.side_effect=lambda texts: np.ones((len(texts),1),dtype="<f4")
    with patch("retrieval.sqlite3.connect",return_value=db),patch("retrieval.Encoder",return_value=model):
        return retrieval.Search()


class ExcerptTests(unittest.TestCase):
    def test_diversity_is_additive_and_explicit_limits_are_strict(self):
        rows=[("A.pdf","text","concept","concept",[],1-j/20) for j in range(6)]
        search=_search(rows+[("B.pdf","text","concept","concept",[],.68)])
        first=search.search("concept",[],limit=6)
        self.assertEqual([h.page for h in first],list(range(1,7)))
        result=search.search("concept",[])
        self.assertEqual(result[:6],first)
        self.assertEqual(result[6].file,"B.pdf")
        self.assertEqual(search.search("concept",[],limit=3),first[:3])
        self.assertEqual(search.search("concept",[],limit=0),[])
        search.prefetch("concept")
        self.assertEqual(search.search("concept",[]),result)
        remote=_search(rows+[("B.pdf","text","oranges","oranges",[],-.1)])
        self.assertEqual(len(remote.search("concept",[])),6)

    def test_table_on_page_does_not_replace_text_or_ocr(self):
        table="Term | Description\n"+"Unrelated | Entry\n"*90
        raw="General introduction. "*61
        match="Solar arrays generate electric power."
        search=_search([("notes.pdf","text",match,raw+match,[table],1),
                        ("deck.pptx","ocr",match,raw,[table],.5)])
        primary,other=search.search("solar arrays",[])
        self.assertIn(match,primary.text[:1350])
        self.assertEqual(primary.kind,"text")
        self.assertIn(match,other.text[:410])
        self.assertEqual(other.ref()["kind"],"ocr")
        self.assertEqual((other.file,other.page),("deck.pptx",2))

    def test_secondary_keeps_late_phrase_in_winning_chunk(self):
        for kind in ("text","ocr"):
            with self.subTest(kind=kind):
                fact="Invoices mature on delivery."
                body="Ordinary terms. "*44+fact
                search=_search([("first.pdf","text",fact,fact,[],1),
                                ("notes.pdf",kind,body,body,[],.4)])
                secondary=search.search("When do invoices mature?",[])[1]
                self.assertIn(fact,secondary.text[:410])
                self.assertIn(secondary.text,body)
                self.assertEqual(secondary.kind,kind)

    def test_long_table_keeps_header_and_late_row_across_chunk_boundary(self):
        header="Site | Product | Description"
        fact="Pine Forest | Apricot | Fruit and nuts"
        table=header+"\n"+"North | Apple | Fresh fruit\n"*120+fact
        body=table[-800:-10]  # the indexed chunk ends mid-row
        search=_search([("deck.pptx","table",body,"General notes",["Other | Fields",table],1)])
        hit=search.search("Which product is grown at Pine Forest?",[])[0]
        self.assertEqual(hit.kind,"table")
        self.assertIn(fact,hit.text[:1900])
        self.assertTrue(hit.text.startswith(header))
        self.assertNotIn("Other | Fields",hit.text)
        self.assertLessEqual(len(hit.text),1900)

    def test_small_tables_and_numbered_source_lists_stay_complete(self):
        table="Sensor | Units\nBarometer | hPa\nThermometer | C"
        raw="Three stages\nShipping\nDelivery\nReturns"
        search=_search([("deck.pptx","table","Barometer | hPa",raw,[table],1),
                        ("notes.pdf","text","Shipping Delivery Returns",raw,[],.5)])
        table_hit,list_hit=search.search("Barometer",[])
        self.assertEqual(table_hit.text,table)
        self.assertIn("2. Delivery",list_hit.text)


if __name__=="__main__":
    unittest.main()
