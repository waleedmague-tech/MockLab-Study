"""The study window. Tk stays on the GUI thread. One worker owns the model and the search index."""
from __future__ import annotations

import queue
import sqlite3
import threading
import tkinter as tk
from tkinter import ttk

from study import Progress, explain, where

INK, MUTED, TEAL, MINT = "#102e35", "#4e6871", "#006e63", "#e0f5ee"
BG, LINE, WHITE, RED, ROSE = "#f3f7f7", "#d6e2e2", "#ffffff", "#a53333", "#fceaea"
ALL = "All topics"


def slides():
    """The slide index, or nothing when no slides have been added."""
    try:
        from retrieval import Search
        return Search()
    except (ImportError, OSError, RuntimeError, sqlite3.Error):
        return None


class Tutor(threading.Thread):
    """Loads the local model on the first request and releases it when the window closes."""

    def __init__(self, stop, results):
        super().__init__(name="MockLab tutor", daemon=False)
        self.stop, self.results = stop, results
        self.requests = queue.SimpleQueue()

    def run(self):
        while not self.stop.is_set():
            job = self.requests.get()
            if job is None:
                return
            search = None
            try:
                from backend import LocalAI
                with LocalAI(self.stop) as ai:
                    models = ai.installed()
                    if not models:
                        raise RuntimeError("Run Setup.cmd first. No local model is installed.")
                    while job is not None and not self.stop.is_set():
                        ticket, item, choice = job
                        if search is None and not item.get("excerpt"):
                            search = slides()
                        self.results.put((ticket, explain(ai, models[0], item, choice, search), None))
                        job = self.requests.get()
                return
            except Exception as exc:
                if not self.stop.is_set():
                    self.results.put((job[0], None, str(exc) or type(exc).__name__))

    def close(self):
        self.stop.set()
        self.requests.put(None)


class StudyWindow:
    def __init__(self, parent, bank, scale=1.0, progress=None, tutor=None, on_close=lambda: None):
        self.bank, self.scale, self.on_close = bank, scale, on_close
        self.progress = progress or Progress()
        self.results = queue.SimpleQueue()
        self.tutor = tutor or Tutor(threading.Event(), self.results)
        self.started = tutor is not None
        self.items, self.index, self.score = [], 0, 0
        self.choice, self.checked, self.ticket = None, False, 0
        p = self.px
        self.window = w = tk.Toplevel(parent, bg=BG)
        w.title("MockLab · Study")
        w.geometry(f"{p(760)}x{p(720)}")
        w.minsize(p(620), p(600))
        w.protocol("WM_DELETE_WINDOW", self.close)

        top = tk.Frame(w, bg=BG)
        top.pack(fill="x", padx=p(24), pady=(p(18), p(10)))
        self.chapter = ttk.Combobox(top, state="readonly", width=16, font=("Segoe UI", 10),
                                    values=[ALL, *sorted({q["file"] for q in bank})])
        self.chapter.set(ALL)
        self.chapter.pack(side="left")
        self.chapter.bind("<<ComboboxSelected>>", lambda _: self.begin())
        self.status = self.label(top, "", 10, color=MUTED)
        self.status.pack(side="right")

        foot = tk.Frame(w, bg=BG)
        foot.pack(side="bottom", fill="x", padx=p(24), pady=p(16))
        self.next = ttk.Button(foot, text="Check answer", style="Start.TButton", command=self.advance)
        self.next.pack(side="right")
        self.help = ttk.Button(foot, text="Explain with sources", style="White.TButton", command=self.ask)
        self.help.pack(side="right", padx=p(10))

        card = tk.Frame(w, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=p(24))
        self.prompt = self.label(card, "", 13, True)
        self.prompt.configure(wraplength=p(660), justify="left")
        self.prompt.pack(anchor="w", padx=p(20), pady=(p(18), p(12)))
        self.options = []
        for i in range(4):
            option = tk.Button(card, font=("Segoe UI", 11), anchor="w", justify="left", relief="flat",
                               bd=0, padx=p(14), pady=p(9), wraplength=p(620), fg=INK,
                               disabledforeground=INK, highlightthickness=1, highlightbackground=LINE,
                               command=lambda k="ABCD"[i]: self.pick(k))
            option.pack(fill="x", padx=p(20), pady=p(4))
            self.options.append(option)
            w.bind("abcd"[i], lambda _, k="ABCD"[i]: self.pick(k))
        w.bind("<Return>", lambda _: self.advance())
        self.notes = tk.Text(card, font=("Segoe UI", 10), bg=WHITE, fg=INK, relief="flat", wrap="word",
                             height=9, padx=0, pady=0, spacing3=p(5), state="disabled", cursor="arrow")
        self.notes.tag_configure("head", font=("Segoe UI", 10, "bold"), foreground=TEAL)
        self.notes.tag_configure("miss", font=("Segoe UI", 10, "bold"), foreground=RED)
        self.notes.tag_configure("muted", foreground=MUTED)
        self.notes.pack(fill="both", expand=True, padx=p(20), pady=(p(12), p(14)))
        self.timer = w.after(100, self.poll)
        self.begin()

    def px(self, n):
        return round(n * self.scale)

    def label(self, parent, text, size, bold=False, color=INK):
        return tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                        fg=color, bg=parent["background"])

    def write(self, *parts):
        self.notes.configure(state="normal")
        self.notes.delete("1.0", "end")
        for text, tag in parts:
            self.notes.insert("end", text + "\n", tag)
        self.notes.configure(state="disabled")

    def begin(self):
        chapter = self.chapter.get()
        self.items = self.progress.queue(self.bank, None if chapter == ALL else chapter)
        self.index = self.score = 0
        self.show()

    def show(self):
        self.choice, self.checked = None, False
        self.ticket += 1  # A late explanation for an earlier question is dropped.
        self.help.configure(state="disabled")
        if self.index >= len(self.items):
            return self.summary()
        item = self.items[self.index]
        self.status.configure(text=f"Question {self.index + 1} of {len(self.items)}   ·   {self.score} correct")
        self.prompt.configure(text=item["prompt"])
        for option in self.options:
            option.pack_forget()
        for letter, option, text in zip("ABCD", self.options, item["choices"]):
            option.configure(text=f"{letter}.  {text}", state="normal", bg=BG, activebackground=MINT)
            option.pack(fill="x", padx=self.px(20), pady=self.px(4), before=self.notes)
        self.next.configure(text="Check answer", state="disabled")
        self.write(("Commit to an answer first. The explanation unlocks after you check it.", "muted"))

    def pick(self, letter):
        if self.checked or self.index >= len(self.items):
            return
        if letter not in "ABCD"[:len(self.items[self.index]["choices"])]:
            return
        self.choice = letter
        for k, option in zip("ABCD", self.options):
            option.configure(bg=MINT if k == letter else BG)
        self.next.configure(state="normal")

    def advance(self):
        if self.index >= len(self.items):
            return self.begin()
        if self.choice is None:
            return
        if self.checked:
            self.index += 1
            return self.show()
        item = self.items[self.index]
        self.checked = True
        correct = self.choice == item["key"]
        self.score += correct
        card = self.progress.record(item, correct)
        for k, option in zip("ABCD", self.options):
            option.configure(state="disabled", bg=MINT if k == item["key"] else ROSE if k == self.choice else BG)
        self.status.configure(text=f"Question {self.index + 1} of {len(self.items)}   ·   {self.score} correct")
        self.next.configure(text="Next" if self.index + 1 < len(self.items) else "Finish")
        self.help.configure(state="normal")
        self.write(("Correct" if correct else f"Not quite. The answer is {item['key']}.", "head" if correct else "miss"),
                   (f"Topic: {where(item)}", ""),
                   (f"Next review {card['due']}.", "muted"))

    def ask(self):
        if not self.checked:
            return
        if not self.started:
            self.started = True
            self.tutor.start()
        self.help.configure(state="disabled")
        self.write(("Reading your notes. The first explanation takes longer while the model loads.", "muted"))
        self.tutor.requests.put((self.ticket, self.items[self.index], self.choice))

    def explained(self, note):
        parts = [("Why", "head"), (note["why"], "")]
        if note["misconception"]:
            parts += [("Your choice", "miss"), (note["misconception"], "")]
        if note["verified"]:
            parts += [(f"Quoted from {where(note['source'])}", "head"), (f"“{note['quote']}”", "")]
        else:
            parts += [("No exact quote was found in your notes or slides. Check this explanation yourself.", "miss")]
        if note["hint"]:
            parts += [("Remember", "head"), (note["hint"], "")]
        self.write(*parts)

    def poll(self):
        self.timer = self.window.after(100, self.poll)
        while True:
            try:
                ticket, note, error = self.results.get_nowait()
            except queue.Empty:
                return
            if ticket != self.ticket:
                continue
            if error:
                notes = self.items[self.index].get("excerpt")
                self.write((error, "miss"), *([("From the quiz notes", "head"), (notes, "")] if notes else []))
                self.help.configure(state="normal")
            else:
                self.explained(note)

    def summary(self):
        for option in self.options:
            option.pack_forget()
        self.prompt.configure(text=f"{self.score} of {len(self.items)} correct" if self.items else "Nothing due here today")
        self.status.configure(text="Session complete")
        self.next.configure(text="Study again", state="normal")
        parts = [("Progress by topic", "head")]
        for file, row in self.progress.chapters(self.bank).items():
            rate = f"{100 * row['right'] // row['attempts']}% correct" if row["attempts"] else "not started"
            parts.append((f"{file}   {row['seen']} of {row['total']} seen   ·   {rate}   ·   {row['due']} due", ""))
        self.write(*parts)

    def close(self):
        self.tutor.close()
        self.window.after_cancel(self.timer)
        self.window.destroy()
        self.on_close()
