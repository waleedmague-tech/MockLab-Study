"""MockLab's Windows control panel. All Tk operations stay on the GUI thread."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk


HOME = Path.home() / ".mocklab"
MODES = {
    "course": ("Course test", "Test the local model on the 320 course questions. Its answers are graded afterwards."),
    "review": ("Retest", "Rerun the questions the model missed or misread in the last full course test."),
    "demo": ("Quick test", "Run 5 questions on the bundled test page."),
    "benchmark": ("Benchmark", "Run 100 questions and save accuracy, timings and resource usage."),
    "unseen": ("Challenge", "Run 15 questions kept apart from the benchmark and model comparison."),
    "calibrate": ("Compare", "Compare the installed models on a separate set of questions."),
}
BROWSERS = {
    "Chromium": "chromium",
    "Google Chrome": "chrome",
    "Brave": "brave",
    "Firefox": "firefox",
}
INK = "#102e35"
MUTED = "#4e6871"
TEAL = "#006e63"
MINT = "#e0f5ee"
BG = "#f3f7f7"
LINE = "#d6e2e2"
WHITE = "#ffffff"
RED = "#a53333"


def entries(file: Path) -> list[str]:
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
        if isinstance(data, list):
            return list(dict.fromkeys(x for x in data if isinstance(x, str) and x.strip()))
    except (OSError, ValueError):
        pass
    return []


def worker(args, stop: threading.Event, events: queue.SimpleQueue):
    """Deliver only plain data to the GUI, including startup errors."""
    def emit(message: str, current: int = 0, total: int = 0):
        events.put(("update", str(message), current, total))

    try:
        from runner import run
        events.put(("done", str(run(*args, stop, emit) or "Finished."), False))
    except Exception as exc:
        events.put(("done", str(exc) or type(exc).__name__, True))


class Panel:
    def __init__(self, window: tk.Tk, instance=None):
        self.window = window
        self.instance = instance
        self.events = queue.SimpleQueue()
        self.stop = threading.Event()
        self.running = self.closing = False
        self.study = None
        self.items = []
        self.mode = tk.StringVar(window, "demo")
        self.model_names = {"Automatic": "auto"}
        self.scale = window.winfo_fpixels("1i") / 96.0
        self.models()
        window.title("MockLab")
        window.configure(bg=BG)
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.styles()
        p = self.px
        margin = p(26)
        top = tk.Frame(window, bg=BG)
        top.pack(fill="x", padx=margin, pady=(p(22), p(18)))
        self.logo(top)
        name = tk.Frame(top, bg=BG)
        name.pack(side="left", padx=p(12))
        self.text(name, "MockLab", 18, True).pack(anchor="w")
        self.text(name, "Local AI study coach", 10, color=MUTED).pack(anchor="w")
        ttk.Button(top, text="Open reports", style="White.TButton",
                   command=self.reports).pack(side="right")
        self.workbook_button=ttk.Button(top,text="Workbook",style="White.TButton",
                            command=lambda:self.open_book("-Workbook.pdf"))
        if (HOME/"practice"/"E-Business-320-Workbook.pdf").is_file():
            self.workbook_button.pack(side="right",padx=p(7))

        coach = tk.Frame(window, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        coach.pack(fill="x", padx=margin, pady=(0, p(12)))
        pick = tk.Frame(coach, bg=WHITE)
        pick.pack(side="bottom", fill="x", padx=p(20), pady=(0, p(16)))
        self.deck = self.combo(pick, [])
        self.deck.configure(width=30)
        self.deck.pack(side="left")
        self.deck.bind("<<ComboboxSelected>>", lambda _: self.choose_deck(self.deck.get()))
        self.add_button = ttk.Button(pick, text="Add question", style="White.TButton", command=self.new_question)
        self.add_button.pack(side="right")
        self.import_button = ttk.Button(pick, text="Import quiz", style="White.TButton", command=self.import_quiz)
        self.import_button.pack(side="right", padx=p(7))
        about = tk.Frame(coach, bg=WHITE)
        about.pack(side="left", padx=p(20), pady=p(16))
        self.text(about, "Study", 12, True).pack(anchor="w")
        self.study_info = self.text(about, "", 10, color=MUTED)
        self.study_info.pack(anchor="w", pady=(p(3), 0))
        self.study_button = ttk.Button(coach, text="Start studying", style="Start.TButton",
                                       command=self.open_study)
        self.study_button.pack(side="right", padx=p(16))

        card = tk.Frame(window, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="x", padx=margin)
        body = tk.Frame(card, bg=WHITE)
        body.pack(fill="x", padx=p(20), pady=p(18))
        self.text(body, "Model evaluation", 12, True).pack(anchor="w")
        tabs = tk.Frame(body, bg=LINE)
        tabs.pack(fill="x", pady=(p(8), p(9)))
        self.tabs = []
        from decks import COURSE
        # The course runs need a private 320-question bank, so other users never see them.
        modes = [m for m in MODES if m not in ("course", "review") or COURSE.is_file()]
        for i, mode in enumerate(modes):
            title = MODES[mode][0]
            tabs.columnconfigure(i, weight=1, uniform="tabs")
            button = ttk.Radiobutton(tabs, text=title, variable=self.mode, value=mode,
                                     style="Mode.TRadiobutton", command=self.configure)
            button.grid(row=0, column=i, sticky="nsew", padx=(1, int(i == len(modes) - 1)), pady=1)
            self.tabs.append(button)
        self.note = self.text(body, "", 10, color=MUTED)
        self.note.configure(wraplength=p(636),justify="left")
        self.note.pack(anchor="w")
        fields = tk.Frame(body, bg=WHITE)
        fields.pack(fill="x", pady=(p(20), 0))
        fields.columnconfigure(0, weight=1, uniform="fields")
        fields.columnconfigure(1, weight=1, uniform="fields")
        self.input_label = self.text(fields, "Browser", 10, True)
        self.input_label.grid(row=0, column=0, sticky="w")
        self.text(fields, "Model", 10, True).grid(row=0, column=1, sticky="w", padx=(p(9), 0))
        self.browser = self.combo(fields, list(BROWSERS))
        self.browser.grid(row=1, column=0, sticky="ew", padx=(0, p(9)), pady=(p(6), 0))
        self.model = self.combo(fields, list(self.model_names))
        self.model.grid(row=1, column=1, sticky="ew", padx=(p(9), 0), pady=(p(6), 0))

        library = tk.Frame(window, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        library.pack(fill="x", padx=margin, pady=(p(12),0))
        desc = tk.Frame(library,bg=WHITE)
        desc.pack(side="left",padx=p(16),pady=p(11))
        self.text(desc,"Study library",10,True).pack(anchor="w")
        self.library_info=self.text(desc,"",9,color=MUTED)
        self.library_info.pack(anchor="w")
        self.index_button=ttk.Button(library,text="Update index",style="White.TButton",
            command=lambda:self.start(index_only=True))
        self.index_button.pack(side="right",padx=(p(7),p(12)))
        ttk.Button(library,text="Sources",style="White.TButton",
                   command=self.open_sources).pack(side="right")
        self.book_button=ttk.Button(library,text="Booklet",style="White.TButton",
                   command=self.open_book)
        if (HOME/"practice"/"E-Business-320.html").is_file():
            self.book_button.pack(side="right",padx=p(7))

        status = tk.Frame(window, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        status.pack(fill="both", expand=True, padx=margin, pady=(p(14), 0))
        line = tk.Frame(status, bg=WHITE)
        line.pack(fill="x", padx=p(20), pady=(p(16), p(12)))
        self.state = self.text(line, "Ready", 11, True, TEAL)
        self.state.pack(side="left")
        self.count = self.text(line, "", 10, True, MUTED)
        self.count.pack(side="right")
        self.bar = ttk.Progressbar(status, style="Run.Horizontal.TProgressbar")
        self.bar.pack(fill="x", padx=p(20))
        self.message = self.text(status, "", 10, color=MUTED)
        self.message.configure(wraplength=p(587), justify="left")
        self.message.pack(anchor="w", padx=p(20), pady=(p(12), p(17)))

        footer = tk.Frame(window, bg=BG)
        footer.pack(fill="x", padx=margin, pady=p(20))
        self.text(footer, "Runs locally. Nothing leaves this PC.", 9, color=MUTED).pack(side="left")
        self.start_button = ttk.Button(footer, text="Run evaluation", width=15,
                                       style="Start.TButton", command=self.start)
        self.start_button.pack(side="right")
        self.stop_button = ttk.Button(footer, text="Stop", width=8, style="Stop.TButton",
                                      command=self.cancel, state="disabled")
        self.stop_button.pack(side="right", padx=p(10))
        window.bind("<Destroy>", self.destroyed, add="+")
        self.configure()
        window.minsize(p(692), p(495))
        window.resizable(False, False)
        self.poll_timer = window.after(100, self.poll)

    def px(self, n):
        return round(n * self.scale)

    def text(self, parent, value, size=10, bold=False, color=INK):
        return tk.Label(parent, text=value, font=("Segoe UI", size, "bold" if bold else "normal"),
                        fg=color, bg=parent["background"], padx=0, pady=0, borderwidth=0)

    def combo(self, parent, options):
        field = ttk.Combobox(parent, values=options, state="readonly", width=15,
                             font=("Segoe UI", 10), exportselection=False)
        if options:
            field.current(0)
        return field

    def styles(self):
        p = self.px
        s = ttk.Style(self.window)
        s.theme_use("clam")
        font = ("Segoe UI", 10, "bold")
        self.window.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))
        s.configure("TCombobox", padding=p(7), arrowsize=p(15), bordercolor=LINE,
                    lightcolor=WHITE, darkcolor=WHITE, arrowcolor=TEAL)
        s.map("TCombobox", foreground=[("disabled", MUTED), ("readonly", INK)],
              fieldbackground=[("disabled", BG), ("readonly", WHITE)],
              background=[("readonly", WHITE)], bordercolor=[("focus", TEAL), ("active", TEAL)],
              selectbackground=[("readonly", MINT)], selectforeground=[("readonly", INK)])
        s.layout("Mode.TRadiobutton", [("Radiobutton.padding",
                                        {"sticky": "nsew", "children": [
                                            ("Radiobutton.focus", {"sticky": "nsew", "children": [
                                                ("Radiobutton.label", {"sticky": "nsew"})]})]})])
        s.configure("Mode.TRadiobutton", padding=(p(4), p(10)), font=font,
                    anchor="center", foreground=INK, background=BG, focuscolor=TEAL)
        s.map("Mode.TRadiobutton", background=[("selected", MINT), ("active", "#ecf2f2")],
              foreground=[("selected", TEAL), ("disabled", MUTED)])
        if "Flat.pbar" not in s.element_names():
            s.element_create("Flat.pbar", "from", "default", "Horizontal.Progressbar.pbar")
        s.layout("Run.Horizontal.TProgressbar", [
            ("Horizontal.Progressbar.trough", {"sticky": "nswe", "children": [
                ("Flat.pbar", {"side": "left", "sticky": "ns"})]})])
        s.configure("Run.Horizontal.TProgressbar", troughcolor="#e6eeee", background=TEAL,
                    borderwidth=0, troughborderwidth=0, bordercolor="#e6eeee", thickness=p(6))
        for style, fg, bg, hover in [("White", INK, WHITE, MINT),
                                      ("Start", WHITE, TEAL, "#00584f"),
                                      ("Stop", RED, WHITE, "#fceaea")]:
            theme = style + ".TButton"
            border = TEAL if style == "Start" else LINE
            s.configure(theme, font=font, padding=(p(14), p(9)), foreground=fg,
                        background=bg, bordercolor=border, lightcolor=bg,
                        darkcolor=bg, focuscolor=fg, relief="flat")
            colors = [("disabled", "#e3ebec"), ("pressed", hover), ("active", hover)]
            s.map(theme, foreground=[("disabled", "#6f8486")], background=colors, lightcolor=colors,
                  darkcolor=colors, bordercolor=[("disabled", LINE), ("focus", fg)])

    def logo(self, parent):
        p = self.px
        size = p(48)
        logo = tk.PhotoImage(master=parent, width=size, height=size)
        for y in range(size):
            dy = max(0, p(12) - min(y, size - 1 - y))
            trim = round(p(12) - (p(12) ** 2 - dy * dy) ** .5)
            logo.put(TEAL, to=(trim, y, size - trim, y + 1))
        for x, y in [(10, 26), (18, 19), (26, 12)]:
            logo.put("#9ae9ce" if x == 10 else WHITE, to=(p(x), p(y), p(x + 5), p(36)))
        logo.put("#9ae9ce", to=(p(34), p(12), p(39), p(17)))
        self.icon = logo
        parent.winfo_toplevel().iconphoto(True, logo)
        tk.Label(parent, image=logo, bg=BG, bd=0).pack(side="left")

    def models(self):
        names = entries(HOME / "models.json") or ["qwen3.5:4b", "qwen3.5:9b"]
        self.model_names = {"Automatic": "auto", **{name: name for name in names if name != "auto"}}

    def configure(self):
        try:
            stats = json.loads((HOME/"library.json").read_text(encoding="utf-8"))
            self.library_info.configure(text=f"{len(stats['files'])} files   ·   {stats['pages']} pages / slides")
        except (OSError,ValueError,KeyError,TypeError):
            self.library_info.configure(text="Add PDFs or PowerPoint files")
        self.index_button.configure(state="disabled" if self.running else "normal")
        self.book_button.configure(state="normal" if (HOME/"practice"/"E-Business-320.html").is_file() else "disabled")
        self.workbook_button.configure(state="normal" if (HOME/"practice"/"E-Business-320-Workbook.pdf").is_file() else "disabled")
        mode = self.mode.get()
        self.note.configure(text=MODES[mode][1], fg=MUTED)
        active = not self.running
        if self.state["text"] == "Ready":
            self.message.configure(text="Evaluations use a private background browser and the bundled test pages.")
        if mode in {"course","review"} and not (HOME/"practice"/"E-Business-320.json").is_file():
            self.note.configure(text="Restore the course bank in the practice folder to run this mode.",fg=RED)
            active=False
        elif mode=="review" and not any((HOME/"reports").glob("*-course-*.html")):
            self.note.configure(text="Complete a Course test first. The retest creates a separate report.",fg=MUTED)
            active=False
        self.models()
        self.model.configure(values=list(self.model_names))
        if mode == "calibrate":
            self.model.set("All installed models")
        elif self.model.get() not in self.model_names:
            self.model.current(0)
        self.model.configure(state="disabled" if self.running or mode == "calibrate" else "readonly")
        self.browser.configure(state="disabled" if self.running else "readonly")
        self.refresh_study()
        active = active and self.study is None
        for tab in self.tabs:
            tab.configure(state="disabled" if self.running else "normal")
        self.start_button.configure(state="normal" if active else "disabled")
        self.stop_button.configure(state="normal" if self.running and not self.stop.is_set() else "disabled")

    def choose_deck(self, name):
        from backend import save_json
        self.deck.set(name)
        try:
            save_json(HOME / "study-settings.json", {"quiz": name})
        except OSError:
            pass  # The choice still applies until the panel closes.
        self.configure()

    def refresh_study(self):
        from decks import DeckError, available, read
        from study import Progress
        found = available()
        names = list(found)
        self.deck.configure(values=names)
        if self.deck.get() not in found:
            try:
                saved = json.loads((HOME / "study-settings.json").read_text(encoding="utf-8")).get("quiz")
            except (OSError, ValueError, AttributeError):
                saved = None
            self.deck.set(saved if saved in names else names[0] if names else "")
        self.items = []
        free = not self.running and self.study is None
        problem = "Import a quiz or add a question to begin."
        if self.deck.get():
            try:
                self.items = read(found[self.deck.get()])
            except DeckError as exc:
                problem = str(exc)
        self.deck.configure(state="readonly" if free and names else "disabled")
        for button in (self.add_button, self.import_button):
            button.configure(state="normal" if free else "disabled")
        self.study_button.configure(state="normal" if self.items and free else "disabled")
        if not self.items:
            self.study_info.configure(text=problem)
            return
        rows = Progress().chapters(self.items).values()
        seen, due = sum(r["seen"] for r in rows), sum(r["due"] for r in rows)
        self.study_info.configure(text=f"{seen} of {len(self.items)} questions seen   ·   {due} due for review")

    def import_quiz(self):
        path = filedialog.askopenfilename(parent=self.window, title="Import a quiz",
                                          filetypes=[("Quiz files", "*.csv *.json")])
        if not path:
            return
        from decks import DeckError, import_file
        try:
            name, count = import_file(path)
        except DeckError as exc:
            self.status_text(str(exc))
            return
        except OSError:
            self.status_text("The quiz could not be saved.")
            return
        self.choose_deck(name)
        self.status_text(f"Imported {count} question{'s' if count != 1 else ''} into {name}.")

    def new_question(self):
        from deck_view import QuestionForm
        from decks import DECKS, available
        own = [name for name, path in available().items() if path.parent == DECKS]
        own.sort(key=lambda name: name != self.deck.get())
        QuestionForm(self.window, own, self.scale, on_save=self.question_saved)

    def question_saved(self, name):
        # Leave a study session that is already open alone.
        if self.study is None and not self.running:
            self.choose_deck(name)

    def open_study(self):
        if self.running or self.study is not None:
            return
        from study_view import StudyWindow
        self.study = StudyWindow(self.window, self.items, self.scale, on_close=self.study_closed)
        self.configure()

    def study_closed(self):
        self.study = None
        self.configure()

    def reports(self):
        try:
            folder = HOME / "reports"
            folder.mkdir(exist_ok=True, parents=True)
            from history_view import history
            try:
                os.startfile(history(folder))
            except OSError:
                os.startfile(folder)
        except OSError:
            self.message.configure(text="Could not open the reports directory.", fg=RED)

    def open_sources(self):
        try:
            folder=HOME/"sources"
            folder.mkdir(exist_ok=True,parents=True)
            os.startfile(folder)
        except OSError:
            self.status_text("The sources folder could not be opened.")

    def open_book(self,suffix=".html"):
        try:
            os.startfile(HOME/"practice"/("E-Business-320"+suffix))
        except OSError:
            self.status_text("The practice booklet could not be opened.")

    def restore(self):
        if not self.closing:
            self.window.deiconify()
            self.window.lift()

    def start(self, index_only=False):
        if self.running or self.closing or self.study is not None:
            return
        mode = "index" if index_only else self.mode.get()
        args = (mode, BROWSERS[self.browser.get()], self.model_names.get(self.model.get(), "auto"))
        self.running = True
        self.stop = threading.Event()
        self.configure()
        self.state.configure(text="Running", fg=TEAL)
        self.message.configure(text="Preparing the local session…", fg=MUTED)
        self.count.configure(text="")
        self.bar.configure(value=0)
        try:
            threading.Thread(target=worker, args=(args, self.stop, self.events),
                             name="MockLab run", daemon=False).start()
        except (RuntimeError, OSError):
            self.events.put(("done", "The worker could not start. Check available memory and retry.", True))

    def status_text(self, message):
        # Keep long backend diagnostics from pushing the Stop control off-screen.
        brief = " ".join(message.split())
        self.message.configure(text=brief if len(brief) <= 225 else brief[:224] + "…")

    def cancel(self):
        if self.running:
            self.stop.set()
            self.state.configure(text="Stopping…")
            self.stop_button.configure(state="disabled")
            self.message.configure(text="Waiting for the session to close.")

    def close(self):
        self.closing = True
        if self.study is not None:
            self.study.close()
        if self.running:
            self.cancel()
        else:
            self.window.destroy()

    def destroyed(self, event):
        if event.widget is self.window:
            self.stop.set()
            self.window.after_cancel(self.poll_timer)

    def poll(self):
        self.poll_timer = self.window.after(50 if self.running else 110, self.poll)
        if self.instance and not self.closing and self.instance.take():
            self.restore()
        for _ in range(100):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "update" and not self.stop.is_set():
                _, message, current, total = event
                self.status_text(message)
                if total > 0:
                    self.bar.configure(value=min(100, 100 * current / total))
                    self.count.configure(text=f"{current} / {total}")
            elif event[0] == "done":
                self.running = False
                if self.closing:
                    self.window.destroy()
                    return
                _, summary, error = event
                stopped = self.stop.is_set()
                state = "Stopped" if stopped else ("Run interrupted" if error else "Finished")
                self.state.configure(text=state, fg=RED if error and not stopped else TEAL)
                self.status_text(summary)
                if not error and not stopped:
                    self.bar.configure(value=100)
                self.configure()


def main():
    from panel_instance import PanelInstance
    with PanelInstance() as instance:
        if not instance.owner:
            instance.signal()
            return
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
        root = tk.Tk()
        Panel(root, instance)
        root.mainloop()


if __name__ == "__main__":
    main()
