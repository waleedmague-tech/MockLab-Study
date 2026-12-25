"""Deterministic checks for retrieval, calculation, review scope and evidence."""
from pathlib import Path
import json
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from course import review_items
from evidence import grid_total
from grounded import passages,transition
from retrieval import Hit,layout


class GroundingTests(unittest.TestCase):
    def test_numbered_steps(self):
        body=layout("Order handling\nFour major stages\nReceive order\nCheck inventory\nPack order\nDelivery")
        self.assertIn("Pack order",transition("The inventory is checked. What comes next?",body))
        self.assertIn("Pack order",transition("Which stage comes before delivery?",body))
        self.assertFalse(transition("Order processing. What comes next?",body))
        self.assertFalse(transition("Delivery. What comes next?",body))
        self.assertFalse(transition("What is the total?",body))

    def test_rectangular_columns(self):
        body=layout("Output    July    August\nEast       291     385\nWest       252     314")
        self.assertIn("West / August = 314",body)
        self.assertIn("East / July = 291",body)
        self.assertNotIn("East / July = 314",body)
        ragged=layout("Output    July    August\nEast       291     385\nWest       252")
        self.assertNotIn(" / ",ragged)

    def test_all_citable_indices_are_present(self):
        hits=[Hit("study.pdf",n,"table",str(n)+"r"*2150,0.,0.,False) for n in range(10)]
        excerpt=passages(hits,list(range(9,-1,-1)))
        self.assertEqual(list(excerpt),list(range(9,-1,-1)))
        self.assertLessEqual(sum(map(len,excerpt.values())),6100)
        self.assertTrue(all(len(v)>=210 and v.startswith(str(k)) for k,v in excerpt.items()))

    def test_unsold_inventory(self):
        q=SimpleNamespace(prompt="How many units remain unsold across all stores?",verified=True,metadata={})
        q.metadata["numeric_grid"]=[["store","sold","stock"],["A","24","62"],["B","12","41"],["C","73","73"]]
        self.assertEqual(grid_total(q)[0],"67")
        q.verified=False
        self.assertIsNone(grid_total(q))
        q.verified=True
        q.prompt="How many units remain unsold across both stores?"
        self.assertIsNone(grid_total(q))
        q.metadata["numeric_grid"].pop()
        q.metadata["numeric_grid"][1][1]="63"
        self.assertIsNone(grid_total(q))
        q.metadata["numeric_grid"][1][1]="40"
        q.metadata["numeric_grid"][2][0]="total"
        self.assertIsNone(grid_total(q))

    def test_review_subset_and_stale_key(self):
        with tempfile.TemporaryDirectory() as work:
            here=Path(work)
            bank=here/"bank.json"
            original=[dict(prompt=f"item {j}",choices=["one","two"],key="A") for j in range(320)]
            bank.write_text(json.dumps(original),encoding="utf8")
            rows=[dict(number=j+1,grade=dict(prompt=item["prompt"],choices=item["choices"],
                  expected=["A"],correct=j!=5),recognized=j!=7,verification=dict(general_fallback=j==12))
                  for j,item in enumerate(original)]
            completed=here/"001-course-model.json"
            completed.write_text(json.dumps(dict(status="complete",items=rows)),encoding="utf8")
            (here/"002-course-model.json").write_text(json.dumps(dict(status="stopped",items=[])),encoding="utf8")
            with patch("course.BANK",bank):
                self.assertEqual(review_items(here),([6,8,13],completed.name))
                original[7]["key"]="B"
                bank.write_text(json.dumps(original),encoding="utf8")
                with self.assertRaises(RuntimeError):
                    review_items(here)
