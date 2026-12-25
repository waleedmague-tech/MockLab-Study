"""In-memory retrieval checks. No user index, model files or GPU required."""
import sqlite3
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

import library
import retrieval


def make_search():
    db=sqlite3.connect(":memory:")
    library.initialize(db)
    terms=["fruit","pear","apple"]
    for index,term in enumerate(terms):
        db.execute("insert into pages values(?,?,?,?,?,?)",("test",index,term,"[]","",0))
        embedding=np.eye(3,dtype="<f4")[index].tobytes()
        db.execute("insert into passages values(?,?,?,?,?)",("test",index,"text",term,embedding))
    encoder=Mock()
    encoder.encode.side_effect=lambda texts: np.array([
        [float(word in text.lower()) for word in terms] for text in texts],dtype="<f4")
    with patch("retrieval.sqlite3.connect",return_value=db), patch("retrieval.Encoder",return_value=encoder):
        return retrieval.Search()


class PrefetchTests(unittest.TestCase):
    def test_reuse_and_choice_ranking(self):
        search=make_search()
        search.bm25=Mock(wraps=search.bm25)
        question="Which fruit?"
        self.assertEqual(search.prefetch(["",question,"  WHICH   FRUIT? "]),1)
        self.assertEqual(search.prefetch(question),0)
        search.encoder.encode.reset_mock()
        search.bm25.reset_mock()
        observed=[]
        for choices in (["pear","plum"],["plum","apple"],[]):
            actual=search.search(question,choices)
            baseline=make_search().search(question,choices)
            self.assertEqual(actual,baseline)
            observed.append(actual[1].text)
        self.assertEqual(observed[:2],["pear","apple"])
        self.assertEqual(search.encoder.encode.call_args_list,
                         [call(["Which fruit? pear","Which fruit? plum"]),
                          call(["Which fruit? plum","Which fruit? apple"])])
        self.assertEqual(search.bm25.call_args_list,[call("pear"),call("plum"),call("plum"),call("apple")])

    def test_bounded_recent_prompts(self):
        search=make_search()
        self.assertEqual(search.prefetch(f"prompt {i}" for i in range(30)),24)
        search.search("prompt 6",[])
        self.assertEqual(search.prefetch(["prompt 6","prompt 30"]),1)
        self.assertEqual(search.prefetch(["prompt 6","prompt 7"]),1)
        self.assertEqual(len(search._prefetched),24)
        self.assertEqual(make_search().prefetch("prompt 6"),1)


if __name__=="__main__":
    unittest.main()
