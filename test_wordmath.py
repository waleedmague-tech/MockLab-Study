import unittest

from wordmath import check_word_problem


class TestWordMath(unittest.TestCase):
    def test_periods(self):
        for problem, expected in [
            ("Two bells ring together now. One rings every 9 minutes and the other every 12 minutes. "
             "How many minutes until they next ring together?", "36"),
            ("Two lights blink simultaneously. They blink every 3 and 7 seconds, respectively. "
             "In how many seconds will they flash together again?", "21"),
            ("Two buses leave at the same time. One departs every 15 minutes, the other every 5 minutes. "
             "How many minutes before they depart together again?", "15"),
            ("Three alarms sound together. One sounds every 4 hours, one every 5 hours and one every 6 hours. "
             "How many hours until all three next sound at the same time?", "60"),
        ]:
            with self.subTest(problem=problem):
                self.assertEqual(check_word_problem(problem)[0], expected)

    def test_fractions(self):
        for problem, expected in [
            ("Eva reads one third of a 150-page book, then half the remaining pages. "
             "How many pages are unread?", "50"),
            ("Max reads 2/5 of a 200-page novel, then reads 3/4 of the rest. "
             "How many pages remain unread?", "30"),
            ("A box has 80 marbles. Ana takes a quarter of them, then she takes half of the remainder. "
             "How many marbles remain?", "30"),
            ("Tom spends 20% of his $250, then one-half of what is left. "
             "How much money is left?", "100"),
            ("Sally sells two thirds of 90 tickets and then sells a fifth of the remaining tickets. "
             "How many tickets are left?", "24"),
        ]:
            with self.subTest(problem=problem):
                self.assertEqual(check_word_problem(problem)[0], expected)

    def test_abstains(self):
        for problem in [
            "Bells ring every 4 and 6 minutes. How many minutes until they ring together again?",
            "Bells start together every 4 hours and every 8 minutes. How many minutes until together again?",
            "Lights blink together every 5 and 8 seconds. How many seconds until one blinks again?",
            "Bells sound together every 20 and 15 minutes. How many hours until together again?",
            "Alarms sound together every 3 and 7 days. How many days until they next sound together twice?",
            "Timers run together every 0 and 3 days. How many days before they next start together?",
            "Three bells ring together every 4 and 8 days. How many days until they ring together again?",
            "Timers run together every 99991 and 99989 days. How many days until they next start together?",
            "Pam reads 1/2 of 100 pages, then 1/3 of the book. How many pages remain?",
            "Pam reads 1/2 of 101 pages, then half the remaining pages. How many pages remain?",
            "Pam reads 1/2 of 100 pages, then half the remaining pages. How many pages did Pam read?",
            "Pam reads 1/2 of 100 pages, then half the remaining pages. How many books remain?",
            "Pam reads 1/2 of 100 pages, then half the remaining pages twice. How many pages remain?",
            "Pam reads 1/2 of 100 pages, then 2/0 of the remaining pages. How many pages remain?",
            "Pam reads 1/2 of 100 pages, then two thirds of the original pages. How many pages remain?",
            "Pam reads 1/2 of 100 pages, then 3/2 of the remaining pages. How many pages remain?",
            "Pam skips 1/2 of 100 pages, then half the remaining pages. How many pages are unread?",
            "a" * 2000, "",
        ]:
            with self.subTest(problem=problem):
                self.assertIsNone(check_word_problem(problem))


if __name__ == "__main__":
    unittest.main()
