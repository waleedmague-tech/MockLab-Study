"""Synthetic dials only. The measurement has no access to the question bank."""
import math
import unittest

from PIL import Image, ImageDraw

from clockface import read_clock


def dial(h, m, *, lengths=(.43, .67), extra=None):
    im = Image.new("RGB", (450, 236), "white")
    draw = ImageDraw.Draw(im)
    cx, cy, r = 143, 125, 98
    draw.ellipse((cx-r, cy-r, cx+r, cy+r), outline="#384956", width=4)

    def line(angle, length, width):
        a = math.radians(angle)
        draw.line((cx, cy, round(cx+length*r*math.sin(a)), round(cy-length*r*math.cos(a))),
                  fill="#161e2c", width=width)

    line(h*30+m*.5, lengths[0], 7)
    line(m*6, lengths[1], 4)
    if extra is not None:
        line(extra, .6, 3)
    return im


class ClockTests(unittest.TestCase):
    def test_clockwise_and_moving_hour_hand(self):
        for h, m in [(12, 30), (7, 13), (8, 0), (11, 24), (1, 54), (5, 49)]:
            with self.subTest(h=h, m=m):
                choice = f"{h}:{m:02d}"
                result = read_clock(dial(h, m), ["6:30", choice, "1:02", "4:15"])
                self.assertIsNotNone(result)
                self.assertEqual(result[0], ["B"])
                self.assertIn("minute", result[1])

    def test_abstains(self):
        choices = ["8:16", "4:05", "6:59"]
        for im in (dial(8, 17), dial(8, 16, lengths=(.57, .57)),
                   dial(8, 16, extra=300), dial(12, 0), Image.new("RGB", (50, 50), "white")):
            self.assertIsNone(read_clock(im, choices))
        self.assertIsNone(read_clock(dial(8, 16), choices + ["08:16"]))
        self.assertIsNone(read_clock(dial(8, 16), choices + ["N/A"]))
        two = Image.new("RGB", (900, 236), "white")
        two.paste(dial(8, 16), (0, 0))
        two.paste(dial(4, 5), (450, 0))
        self.assertIsNone(read_clock(two, choices))


if __name__ == "__main__":
    unittest.main()
