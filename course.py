"""Local controlled test. Only the server and post-run grading see key and origin."""
import json
from backend import HOME
from fixture import Exam,Item

BANK=HOME/"practice"/"E-Business-320.json"


def review_items(reports):
    for path in sorted(reports.glob("*-course-*.json"), reverse=True):
        report=json.loads(path.read_text(encoding="utf-8"))
        if report.get("status")!="complete" or len(report["items"])!=320:
            continue
        data=json.loads(BANK.read_text(encoding="utf-8"))
        if len(data)!=320 or any(
                (row["grade"]["prompt"],row["grade"]["choices"],row["grade"]["expected"]) !=
                (r["prompt"],r["choices"],[r["key"]]) for row,r in zip(report["items"],data)):
            raise RuntimeError("The course bank changed. Run the full course again.")
        ids=[row["number"] for row in report["items"] if not row["grade"]["correct"]
             or not row["recognized"] or row["verification"].get("general_fallback")]
        if not ids:
            raise RuntimeError("No missed, misread or general fallback questions to retest.")
        return ids,path.name
    raise RuntimeError("Run a complete course assessment before reviewing misses.")


class Course(Exam):
    def __init__(self,limit=320,offset=0,numbers=None):
        if not BANK.is_file():
            raise RuntimeError("The course question bank is missing from the local practice folder.")
        data=json.loads(BANK.read_text(encoding="utf-8"))
        if len(data)!=320:
            raise RuntimeError("The course bank must contain 320 questions.")
        self.numbers=numbers
        if numbers:
            data=[data[n-1] for n in numbers]
        self._sources=[(r["file"],r["page"]) for r in data]
        bank=tuple(Item("single",r["prompt"],tuple(r["choices"]),(r["key"],)) for r in data)
        super().__init__(limit=limit,offset=offset,bank=bank)

    def results(self):
        grades=super().results()
        for g in grades:
            g["reference"]=self._sources[g["id"]-1]
            if self.numbers:
                g["original_number"]=self.numbers[g["id"]-1]
        return grades


if __name__=="__main__":
    from booklet import render
    print(render(BANK))
