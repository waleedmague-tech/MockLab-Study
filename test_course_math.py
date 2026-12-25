import unittest

from course_math import double_check


class SourceMath(unittest.TestCase):
    def test_complement(self):
        q = "If apps account for 27.5% of orders, what fraction remains outside apps?"
        options = ["72%", "27.5%", "72.5%", "37%"]
        sources = ["Other sectors have 27.5% growth.", "Apps generate 27.5% of orders."]
        self.assertEqual(double_check(q, options, sources)[:2], (["C"], 2))
        self.assertIsNone(double_check(q, options, sources[:1]))
        self.assertIsNone(double_check(q, options + ["72.50%"], sources))

    def test_points(self):
        q = "Retail grew from 24.25% to 31%. How many percentage points did it gain?"
        options = ["6.75", "7.25", "6", "24.25"]
        self.assertEqual(double_check(q, options, [q])[:2], (["A"], 1))
        self.assertIsNone(double_check(q, options, ["Retail grew to 31%"]))
        self.assertIsNone(double_check(q.replace("percentage points", "percent"), options, [q]))
        self.assertIsNone(double_check(q.replace("gain", "lose"), options, [q]))

    def test_ctr(self):
        q = "An email reaches 1,200 recipients. 600 open it and 90 click the offer. What is the CTR?"
        options = ["15%", "50%", "7%", "7.5%"]
        refs = ["E-mail open rate is based on opens.", "Click-through rate, % of e-mail recipients who clicked."]
        self.assertEqual(double_check(q, options, refs)[:2], (["D"], 2))
        self.assertIsNone(double_check(q, options, refs[:1]))
        self.assertIsNone(double_check(q.replace("1,200", "0"), options, refs))
        self.assertIsNone(double_check(q.replace("600", "60"), options, refs))
        self.assertIsNone(double_check(q, ["7.5%", "maybe"], refs))
        self.assertIsNone(double_check(q * 200, options, refs))

    def test_ambiguous_or_negated_percentages(self):
        choices = ["70%", "30%"]
        cases = [
            "30% of households are not online. What percentage is not online?",
            "Apps account for 30% of orders. What share remains inside apps?",
            "Apps account for 30% of orders. What share is outside stores?",
            "Apps account for 30% of orders. What share is left after refunds?",
        ]
        for prompt in cases:
            with self.subTest(prompt=prompt):
                self.assertIsNone(double_check(prompt, choices, [prompt]))
        prompt = "Apps account for 30% of orders. What share is outside apps?"
        self.assertIsNone(double_check(prompt, choices, ["Apps receive orders. Stores have 30% of orders."]))
        self.assertEqual(double_check(prompt, choices, ["Apps receive 30% of orders."])[0], ["A"])

    def test_clicks_must_be_recipient_counts_and_ctr_the_actual_question(self):
        choices = ["4%", "20%"]
        source = ["E-mail CTR is the percentage of recipients who clicked."]
        prompt = "An e-mail reaches 500 recipients. Of these, 100 open it and 20 click the offer. What is its CTR?"
        self.assertEqual(double_check(prompt, choices, source)[0], ["A"])
        for altered in (prompt.replace("20 click", "20 clicks on"),
                        prompt.replace("100 open", "100 do not open"),
                        prompt.replace("What is its CTR?", "For this CTR report, what is the open rate?")):
            self.assertIsNone(double_check(altered, choices, source))
        self.assertIsNone(double_check(prompt, choices, ["E-mail CTR is not the percentage of recipients who clicked."]))

    def test_points_do_not_silently_override_direction_or_other_target(self):
        prompt = "Retail grew from 20% to 40%. How many percentage points did it lose?"
        self.assertIsNone(double_check(prompt, ["20", "40"], [prompt]))
        prompt = "Retail rose from 20% to 40%. How many percentage points remain to reach 90%?"
        self.assertIsNone(double_check(prompt, ["20", "50"], [prompt]))


if __name__ == "__main__":
    unittest.main()
