# MockLab

A study coach for Windows that runs entirely on your own PC. MockLab quizzes you, schedules what you got wrong for review, and explains answers using your own notes and slides. Two sample quizzes are included, and you can add your own.

![Study mode explaining a wrong answer with a quote from the quiz notes](docs/study.png)

## What it does

- **Attempt first.** An explanation unlocks only after you commit to an answer and check it.
- **Cited explanations.** A local vision-language model explains why the answer fits and what your choice got wrong. MockLab shows a quote only if that exact text exists in your notes or slides, and says where. If there is no match, it tells you to check for yourself.
- **Spaced repetition.** Correct answers come back after 1, 3, 7 and 16 days. Misses are due again the same day.
- **Your own quizzes.** Import a spreadsheet or type questions into the app.
- **Progress by topic.** See coverage, accuracy and reviews due for each topic.
- **Model evaluation.** Benchmark the local models on bundled test pages, with reports on accuracy, OCR quality, retrieval rank, latency and VRAM.

MockLab is for practice material. It does not read your screen, control your mouse or open websites you give it.

<details>
<summary>Main window</summary>

![MockLab main window with study progress and model evaluation](docs/panel.png)

</details>

## How it works

```mermaid
flowchart LR
    A[PDF and PPTX slides] --> B[Text and OCR extraction]
    B --> C[(SQLite index)]
    C --> D[BM25 + MiniLM + CLIP search]
    Q[Your checked answer] --> D
    D --> E[Local Qwen model via Ollama]
    E --> F[Exact quote check]
    F --> G[Explanation with page reference]
```

| Area | Files |
| --- | --- |
| Study sessions, scheduling, quote check | `study.py`, `study_view.py` |
| Quizzes, import, question form | `decks.py`, `deck_view.py`, `samples/` |
| Source indexing and hybrid search | `library.py`, `retrieval.py`, `vision_index.py` |
| Local inference with cancellation and deadlines | `backend.py` |
| Evaluation on bundled pages | `session.py`, `fixture.py`, `recognize.py`, `solver.py`, `grounded.py` |
| Reports | `report_view.py`, `history_view.py`, `resources.py` |
| Desktop app | `panel.py`, `Launch.vbs` |

Built with Python 3.12, Tkinter, Ollama, ONNX Runtime, SQLite, Playwright, Windows OCR and Tesseract.

## Try it in a minute

You need Windows and [Python 3.12](https://www.python.org/downloads/). Download this repository, open PowerShell in its folder and run:

```powershell
py -3.12 -m pip install psutil
py -3.12 panel.py
```

Choose a sample quiz and select **Start studying**. This gives you quizzes, review scheduling and the notes written for each question. AI explanations need the full install.

## Full install with AI explanations

You need 64-bit Windows with English OCR and about 20 GB of free disk space. An NVIDIA GPU is recommended.

1. Run `Setup.cmd` once while online. It installs a private Python environment, the models and the test browsers under `%USERPROFILE%\.mocklab`.
2. Open `Launch.vbs`.

## Add your own questions

**Type them in.** Select **Add question**. Paste the sentence from your notes that proves the answer, and explanations will quote it.

**Import a spreadsheet.** Copy [samples/template.csv](samples/template.csv), fill it in with Excel or Google Sheets, save it as CSV, then select **Import quiz**.

| Column | Needed | Contents |
| --- | --- | --- |
| `question` | Yes | The question text |
| `a`, `b`, `c`, `d` | `a` and `b` | Two to four choices |
| `answer` | Yes | The correct letter |
| `source` | No | A topic, or the name of a slide file such as `CH01.pdf` |
| `page` | No | Page or slide number |
| `excerpt` | No | The sentence that proves the answer |

JSON works too. See the files in [samples](samples) for the format.

**Use your slides.** With the full install, select **Sources**, add PDF or PPTX files, then select **Update index**. Questions without an excerpt are explained from your slides.

Your quizzes are saved in `%USERPROFILE%\.mocklab\decks`. To share one, send its JSON file. Only share material you have the right to share.

## Model evaluation

Evaluations test the model, not you. The app serves its own question pages on localhost, reads them as pixels in a private headless browser, and grades the answers after the run. The answer key never reaches the model or the page.

| Run | Purpose |
| --- | --- |
| Quick test | 5 questions |
| Benchmark | 100 questions in several formats |
| Challenge | 15 questions kept apart from the benchmark |
| Compare | Pick the best installed model on 12 calibration questions |

Two more runs, Course test and Retest, appear only if you supply a private 320-question bank at `%USERPROFILE%\.mocklab\practice\E-Business-320.json`. They test the model with slide retrieval.

Rerunning a set after tuning against its mistakes does not measure performance on new questions.

## Tests

```powershell
$env:MOCKLAB_BROWSER_TESTS = "1"   # optional, needs Chrome and Brave
$env:MOCKLAB_LIVE_TESTS = "1"      # optional, needs the installed models
& "$env:USERPROFILE\.mocklab\venv\Scripts\python.exe" -m unittest
```

## Limits

- The model can still explain something badly. A verified quote proves the text is in your notes or slides, not that the reasoning is right.
- OCR of image-only slides can contain mistakes.
- Slides, questions, progress and reports stay in `%USERPROFILE%\.mocklab`. They are not encrypted.

## Licence

[MIT](LICENSE)
