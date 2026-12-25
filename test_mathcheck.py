import unittest

from mathcheck import equivalent, solve_math, verify_independently


class ArithmeticTests(unittest.TestCase):
    def test_exact_written(self):
        cases = {
            "What is 1 + 1?": "2",
            "Find the value of 8 + 2.": "10",
            "Evaluate: 2 + 3 * 4": "14",
            "Calculate (7 − 5) × 12 ÷ 3": "8",
            "1/3 + 0.25": "7/12",
            "0.1 + 0.2 = ?": "0.3",
            "3 x 0.5": "1.5",
            "3² + 2³": "17",
            "Compute -3^2": "-9",
            "(-2)**-3": "-0.125",
            "What is 25% of 160?": "40",
            "2.5 percent of 60": "1.5",
            "3 is what percent of 4?": "75%",
            "What is the average of 1, 2, 3?": "2",
            "Find the mean of -5, 1, and 2.5": "-0.5",
            "Find the median of 19, -3, 2 and 10": "6",
            "The range of 10, 2, 6": "8",
            "What is the square root of 144?": "12",
            "√(9/16)": "0.75",
            "Solve for x: 2x + 3 = 11": "4",
            "Find x if 2x + 4 = 3x + 6": "-2",
            "Find x in 3(x + 2) = 15": "3",
            "Solve: x/3 = 1/6": "0.5",
            "5*(x + 4) = 2*x": "-20/3",
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(solve_math(question, []), [expected])

    def test_choice_order_and_format(self):
        self.assertEqual(solve_math("0.2 + 0.3", ["A. 2", "B. 1/2", "C. 0.55"]), ["B"])
        self.assertEqual(solve_math("Solve x + 5 = 3", ["x = -2", "x = 2"]), ["A"])
        self.assertEqual(solve_math("1 is what percent of 4?", ["20", "25", "40"]), ["B"])
        self.assertEqual(solve_math("1 is what percent of 4?", ["25%", "20%"]), ["A"])

    def test_percentage_and_decimal(self):
        for prompt, expected in [
            ("A bag contains 5 red and 15 blue balls. What percent are red?", "25%"),
            ("A box has 6 green marbles and 4 pink marbles. What percentage of the marbles are pink?", "40%"),
            ("A class has 12 boys and 8 girls. What percentage of the class are boys?", "60%"),
            ("What is the percent increase from 80 to 100?", "25%"),
            ("Find the percentage decrease from 200 to 120.", "40%"),
            ("What is 3/8 as a decimal?", "0.375"),
            ("Write 7/20 as a decimal.", "0.35"),
            ("Express 25% as a decimal.", "0.25"),
            ("Convert 1/2 to a decimal.", "0.5"),
            ("Write 1/3 as a decimal.", None),
            ("A box holds 4 red balls and 5 black hats. What percent are red?", None),
            ("A class has 7 boys and 11 girls. What percent are adults?", None),
            ("What is the percentage increase from 0 to 12?", None),
            ("Find the percentage decrease from 4 to 9.", None),
        ]:
            with self.subTest(prompt=prompt):
                self.assertEqual(solve_math(prompt, []), [expected] if expected else None)
        self.assertEqual(solve_math("3/4 as a decimal?", ["75%", "3/4", "0.75"]), ["C"])

    def test_property_choices(self):
        for prompt, options, expected in [
            ("Which numbers are prime?", ["1", "2", "7", "9"], ["B", "C"]),
            ("Select all prime numbers.", ["A. 19", "B. 27", "C. 37"], ["A", "C"]),
            ("Which of these is a prime number?", ["6", "17", "100"], ["B"]),
            ("Which of these is a prime number?", ["7", "17", "100"], None),
            ("Which values are perfect squares?", ["0", "9", "3", "-1"], ["A", "B"]),
            ("Select all even numbers.", ["-2", "3", "0", "7"], ["A", "C"]),
            ("Which of the following are divisible by 4?", ["8", "6", "12"], ["A", "C"]),
            ("Select all multiples of 6.", ["5", "6", "7", "12"], ["B", "D"]),
            ("Select all factors of 12.", ["7", "3", "2", "9"], ["B", "C"]),
            ("Which fraction is the largest?", ["1/3", "2/5", "3/8"], ["B"]),
            ("Which fraction is smaller?", ["7/8", "9/10"], ["A"]),
            ("Which fractions are greater than 1/2?", ["5/8", "1/3", "4/7"], ["A", "C"]),
            ("Which fractions are equivalent to 0.5?", ["2/4", "1/3", "3/6"], ["A", "C"]),
            ("Which fractions are prime?", ["1/2", "2"], None),
            ("Which fraction is greatest?", ["1/2", "0.5"], None),
            ("Which numbers are divisible by 0?", ["1", "0"], None),
            ("Which numbers are even?", ["4", "a"], None),
            ("Which is not prime?", ["1", "2"], None),
        ]:
            with self.subTest(prompt=prompt, options=options):
                self.assertEqual(solve_math(prompt, options), expected)

    def test_independent_verification(self):
        for prompt, expected in [
            ("Solve for x: 3x + 2 = 17", "5"),
            ("Find x in 3(x + 2) = 15", "x = 3"),
            ("Solve x/3 = 1/6", "1/2"),
            ("5*(x + 4) = 2*x", "-20/3"),
            ("What is (10 - 3) × 8?", "56"),
            ("Evaluate: 0.1 + 0.2", "0.3"),
            ("Calculate 2^3 + (5 * 2)", "18"),
            ("3² + 4²", "25"),
            ("40% of 25", "10"),
            ("Write 3/8 as a decimal.", "0.375"),
        ]:
            with self.subTest(prompt=prompt):
                self.assertTrue(verify_independently(prompt, expected))
                self.assertFalse(verify_independently(prompt, "99"))
        for prompt, answer in [
            ("x=x", "1"), ("x-x=0", "42"), ("0*x = 0", "0"),
            ("x*x=9", "3"), ("x^2=4", "2"), ("1/2x = 4", "8"),
            ("1/0", "1"), ("1/3", "0.33"), ("2^999999", "0"),
            ("__import__('os')", "1"), ("1//2", "0"), ("write 3/8 as a decimal", "3/8"),
        ]:
            with self.subTest(prompt=prompt):
                self.assertFalse(verify_independently(prompt, answer))

    def test_boolean(self):
        for question, result in [
            ("True or false: 5 * 3 = 15", True),
            ("Is 3/2 < 0.5?", False),
            ("7 is greater than 6", True),
            ("3² ≠ 9", False),
            ("2 + 3=4?", False),
            ("2 − 8 ≥ -6", True),
            ("True or false? 0.1 + 0.2 equals 0.3.", True),
        ]:
            with self.subTest(question=question):
                self.assertEqual(solve_math(question, ["False", "True"]), ["B" if result else "A"])
                self.assertEqual(solve_math(question, []), [str(result)])

    def test_abstains(self):
        for question in [
            "12", "5 + 7 meters", "Round 4/3 to one decimal", "3 +",
            "What is 30% of 10 dollars?", "4%3", "sqrt(-1)", "sqrt(2)", "0^0",
            "x = x", "0x = 2", "x - x = 3", "x * x = 4", "1/2x = 4", "1 / 0", "3 + 1/0",
            "x + 2", "1 = 2 = 3", "2(3 + 4)", "6 ÷ 2(1+2)", "1.2.3",
            "True or false: 1 + 2", "1,000 + 3", "average of 1,000, 2,000",
            "2^2^100", "9^32^32", "9" * 2000, "()" * 120, "1+" * 200 + "1",
            "__import__('os')", "open('x')", "lambda:2", "1; 2", "Is 5% of 100?",
        ]:
            with self.subTest(question=question):
                self.assertIsNone(solve_math(question, []))
        for options in [["4", "4.0"], ["3", "5"], ["4", "2+2"], ["4", "4 kg"]]:
            self.assertIsNone(solve_math("2 + 2", options))

    def test_equivalence(self):
        for a, b in [("  New   York  ", "new york"), ("50%", ".5"), ("-0.5", "−1/2"),
                     ("4/8", "0.500"), ("0", "00.0")]:
            self.assertTrue(equivalent(a, b))
        for a, b in [("", ""), (" ", ""), ("1/0", "0"), ("0.33", "1/3"),
                     ("4 kg", "4"), ("50%", "50"), ("0.2", "0.20000000001")]:
            self.assertFalse(equivalent(a, b))


if __name__ == "__main__":
    unittest.main()
