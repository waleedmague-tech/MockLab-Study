"""Offline regression tests. Set MOCKLAB_BROWSER_TESTS=1 for real, isolated browsers."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from backend import Stopped, check
from fixture import Exam
from recognize import parse, recognize, Unreadable
from screen import Line, OCR, browser_session
from solver import solve


class Boundaries(unittest.TestCase):
    def test_stopped(self):
        event=threading.Event()
        event.set()
        with self.assertRaises(Stopped):
            check(event)

    def test_repeat_after_shuffle(self):
        from recognize import Question
        q = Question(1,4,"single","Which option?",["First","Second"],False,{},None,None,None,())
        before = q.identity(None)
        q.choices.reverse()
        self.assertEqual(q.identity(None),before)
        q.prompt = "Which other option?"
        self.assertNotEqual(q.identity(None),before)

    def test_missing_control(self):
        with self.assertRaises(Unreadable):
            parse([Line("Question 2 of 3",5,5,120,25)],[])

    def test_protected(self):
        with self.assertRaises(RuntimeError):
            parse([Line("Sign in",1,1,80,20)],[])

    def test_disagreement(self):
        from types import SimpleNamespace
        from PIL import Image
        q=SimpleNamespace(kind="single",choices=["cat","dog","frog"],prompt="Select an animal.",
                          crop=(0,0,60,60),verified=True,visual=False,metadata={})
        with patch("solver.attempt",side_effect=[["B"],["A"],["C"]]):
            self.assertEqual(solve(None,"",q,Image.new("RGB",(60,60)))[0],[])

    def test_no_repeat_commit(self):
        with Exam(limit=2) as exam:
            data={"step":[exam._nonce],"answer":["D"],"action":["next"]}
            self.assertTrue(exam._submit(data))
            self.assertFalse(exam._submit(data))
            self.assertEqual(len(exam.results()),1)


class Verification(unittest.TestCase):
    def test_consensus_preserves_decimal_points(self):
        from solver import same
        self.assertFalse(same([".5"],["5"]))
        self.assertFalse(same(["3"],["30"]))
        self.assertTrue(same(["0.5"],["1/2"]))
        self.assertTrue(same(["Mercury."],["mercury"]))

    def item(self,text,options,kind="single"):
        return SimpleNamespace(prompt=text,choices=options,targets="ABCDEFGH"[:len(options)],
                               metadata={},kind=kind,verified=True)

    def test_fraction_and_perfect_squares(self):
        from evidence import compare_fractions,confirm_options
        q=self.item("Which fraction is smallest?",["7/11","3/5","9/19"])
        self.assertTrue(compare_fractions(q,["C"]))
        self.assertFalse(compare_fractions(q,["A"]))
        q=self.item("Which integers are perfect squares?",["0","144","27","4"],"multi")
        self.assertTrue(confirm_options(q,["A","B","D"]))
        self.assertFalse(confirm_options(q,["A","B"]))

    def test_unit_consistency(self):
        from evidence import rate_check,confirm_options
        q=self.item("A cyclist covers 15 miles in 0.5 hours. What is the average speed in mph?",
                    ["7.5 mph","30 mph","45 mph"])
        self.assertEqual(rate_check(q),["B"])
        self.assertTrue(confirm_options(q,["B"]))
        q.prompt="A cyclist covers 15 miles in 0.5 hours. What is the average speed in m/s?"
        self.assertIsNone(rate_check(q))

    def test_base_and_sequence(self):
        from evidence import numeric_evidence
        q=self.item("Binary 1101 represents decimal eleven.",["True","False"],"tf")
        self.assertEqual(numeric_evidence(q),["B"])
        q=self.item("What is the next term in 2, 3, 5, 8, 13, 21, ...?",["25","34","42"])
        self.assertEqual(numeric_evidence(q),["B"])
        q.prompt="What is the next term in 1, 3, 4, 9, 10, 21, ...?"
        self.assertIsNone(numeric_evidence(q))

    def test_expression_and_percent(self):
        from mathcheck import solve_math
        self.assertEqual(solve_math("Which expression equals 11 when x = -3?",["-3x + 2","3x + 2"]),["A"])
        self.assertIsNone(solve_math("Which expression equals 11 when x = -3?",["-3x + 2","8 - x"]))
        self.assertEqual(solve_math("A price falls from 150 to 90. What is the percent decrease?",[]),["40%"])

    def test_pixel_counts(self):
        from PIL import Image,ImageDraw
        from evidence import color_check
        im=Image.new("RGB",(400,150),"white")
        draw=ImageDraw.Draw(im)
        for i,color in enumerate(["red","red","green","blue"]):
            x=60+80*i
            draw.ellipse((x-24,51,x+24,99),fill=color)
        q=self.item("How many red circles are in the image?",["1","2","3"])
        self.assertEqual(color_check(im,q),["B"])
        self.assertIsNone(color_check(Image.new("RGB",(300,120),"white"),q))


@unittest.skipUnless(os.environ.get("MOCKLAB_BROWSER_TESTS"),"optional browser regression")
class Browsers(unittest.TestCase):
    def test_no_stale_click(self):
        stop=threading.Event()
        ocr=OCR()
        try:
            with Exam(limit=2) as exam,browser_session("chromium",exam.url,stop) as screen:
                frame,_=screen.stable()
                q=recognize(ocr,frame)
                screen.click(q.targets["A"])
                with self.assertRaisesRegex(RuntimeError,"changed"):
                    screen.submit(frame,q,["B"])
                self.assertEqual(exam.results(),[])
                stop.set()
                with self.assertRaises(Stopped):
                    screen.click(q.next)
        finally:
            ocr.pool.shutdown()
            ocr.tess.End()

    def test_off_scope_navigation(self):
        with Exam(limit=1) as site,Exam(limit=1) as other, \
                browser_session("chromium",site.url,threading.Event()) as screen:
            from playwright.sync_api import Error
            with self.assertRaises(Error):
                screen.page.goto(other.url)
            with self.assertRaises(RuntimeError):
                screen.guard()
            self.assertFalse(site.results() or other.results())

    def test_matrix(self):
        # Input mapping test only. The choices here intentionally need not be correct.
        for name in ("chromium","chrome","brave","firefox"):
            with self.subTest(name=name):
                stop=threading.Event()
                ocr=OCR()
                try:
                    with Exam(limit=7) as exam,browser_session(name,exam.url,stop) as screen:
                        prev=None
                        answers=[["A"],["38"],["A","C"],["B"],["sample"],["C"],[]]
                        for i,value in enumerate(answers,1):
                            frame,prev=screen.stable(prev)
                            q=recognize(ocr,frame)
                            self.assertEqual(q.number,i)
                            screen.submit(frame,q,value)
                            screen.page.wait_for_timeout(150)
                        frame,_=screen.stable(prev)
                        self.assertIsNone(recognize(ocr,frame))
                        self.assertEqual([r["actual"] for r in exam.results()],answers)
                        print("Verified controls",name,flush=True)
                finally:
                    ocr.pool.shutdown()
                    ocr.tess.End()


if __name__=="__main__":
    unittest.main()
