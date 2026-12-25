"""A separate, fixed challenge set for evaluation after model selection."""
from fixture import Exam, bars, calc, diagram, many, one, table, tiles, truth, word


def _clock():
    return diagram(
        '<circle cx="240" cy="88" r="85" stroke="#245364" stroke-width="3" fill="white"/>'
        '<g text-anchor="middle" font-size="21">'
        '<text x="240" y="26">12</text><text x="307" y="95">3</text>'
        '<text x="240" y="163">6</text><text x="173" y="95">9</text></g>'
        '<g stroke="#182d47" stroke-linecap="round">'
        '<path d="M240 88 V34" stroke-width="4" transform="rotate(270 240 88)"/>'
        '<path d="M240 88 V54" stroke-width="8" transform="rotate(82.5 240 88)"/>'
        '</g><circle cx="240" cy="88" r="6" fill="#182d47"/>')


_HOLDOUT = (
    one("Mara overtakes the runner in second place. What is her new position?",
        "First|Second|Third|Fourth", "B"),
    many("Which fractions have terminating decimal expansions?",
         "3/14|9/20|7/8|5/12", "BC"),
    word("What do we call a word that reads the same backward and forward?",
         "palindrome", "a palindrome"),
    truth("Knowing that all finches are birds proves that all birds are finches.", False),
    calc("How many tickets remain unsold across both shows?", 49,
         table(["Show", "Capacity", "Sold"], [["Morning", 90, 63], ["Evening", 120, 98]])),
    one("Which month shows the steepest drop from the preceding month shown?",
        "January|February|March|April", "C",
        bars(["Jan", "Feb", "Mar", "Apr"], [117, 90, 33, 92])),
    many("Which of these countries are landlocked?",
         "Bolivia|Ecuador|Chile|Paraguay", "AD"),
    truth("This pattern is symmetric about its vertical center line.", True,
          tiles("RGBGR/YGGGY")),
    calc("Two bells ring together now. One rings every 6 minutes and the other every 8 minutes. "
         "How many minutes until they next ring together?", 24),
    word("Name the phase change when dry ice turns directly from a solid into a gas.",
         "sublimation"),
    one("What time does the clock show?", "9:15|3:45|9:10|2:45", "D", _clock()),
    many("Which unsigned binary values are greater than decimal ten?",
         "1100|1001|1010|1111", "AD"),
    truth("At fixed mass, doubling the volume halves the density.", True),
    calc("Nia reads one third of a 120-page book, then half the remaining pages. "
         "How many pages are unread?", 40),
    word("What is the name of the line of zero degrees latitude?",
         "equator", "the equator"),
)


class Unseen(Exam):
    """Serve only the independent evaluation set, with the usual private grader."""

    def __init__(self, limit=15, offset=0):
        super().__init__(limit=limit, offset=offset, bank=_HOLDOUT)
