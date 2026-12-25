"""A small form for typing questions into your own quiz."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from decks import DeckError, add_question

INK, MUTED, TEAL, BG, WHITE, RED = "#102e35", "#4e6871", "#006e63", "#f3f7f7", "#ffffff", "#a53333"


class QuestionForm:
    def __init__(self, parent, names, scale=1.0, on_save=lambda name: None, add=add_question):
        self.on_save, self.add = on_save, add
        p = lambda n: round(n * scale)
        self.window = w = tk.Toplevel(parent, bg=BG)
        w.title("MockLab · Add a question")
        w.resizable(False, False)
        w.transient(parent)
        body = tk.Frame(w, bg=BG)
        body.pack(padx=p(24), pady=p(20))
        body.columnconfigure(1, weight=1)

        def label(row, text):
            tk.Label(body, text=text, font=("Segoe UI", 10, "bold"), fg=INK, bg=BG).grid(
                row=row, column=0, sticky="nw", padx=(0, p(14)), pady=p(6))

        def entry(row, **grid):
            field = ttk.Entry(body, font=("Segoe UI", 10), width=54)
            field.grid(row=row, column=1, sticky="ew", pady=p(5), ipady=p(3), **grid)
            return field

        def area(row, height):
            field = tk.Text(body, font=("Segoe UI", 10), width=54, height=height, wrap="word", bg=WHITE, fg=INK,
                            relief="solid", bd=1, padx=p(6), pady=p(5))
            field.grid(row=row, column=1, sticky="ew", pady=p(5))
            for key, step in (("<Tab>", "tk_focusNext"), ("<Shift-Tab>", "tk_focusPrev")):
                field.bind(key, lambda e, step=step: getattr(e.widget, step)().focus() or "break")
            return field

        label(0, "Quiz")
        self.name = ttk.Combobox(body, values=names, font=("Segoe UI", 10))
        self.name.set(names[0] if names else "My questions")
        self.name.grid(row=0, column=1, sticky="ew", pady=p(5))
        label(1, "Question")
        self.prompt = area(1, 3)
        self.choices = []
        for i, letter in enumerate("ABCD"):
            label(2 + i, f"Choice {letter}" + (" (optional)" if i > 1 else ""))
            self.choices.append(entry(2 + i))
        label(6, "Correct answer")
        self.key = ttk.Combobox(body, values=list("ABCD"), state="readonly", width=5, font=("Segoe UI", 10))
        self.key.grid(row=6, column=1, sticky="w", pady=p(5))
        label(7, "Topic (optional)")
        self.topic = entry(7)
        label(8, "Notes (optional)")
        self.excerpt = area(8, 3)
        tk.Label(body, text="Paste the sentence from your notes that proves the answer. Explanations quote from it.",
                 font=("Segoe UI", 9), fg=MUTED, bg=BG).grid(row=9, column=1, sticky="w")
        foot = tk.Frame(body, bg=BG)
        foot.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(p(16), 0))
        self.message = tk.Label(foot, text="", font=("Segoe UI", 10), fg=RED, bg=BG)
        self.message.pack(side="left")
        ttk.Button(foot, text="Save question", style="Start.TButton", command=self.save).pack(side="right")
        ttk.Button(foot, text="Close", style="White.TButton", command=w.destroy).pack(side="right", padx=p(10))
        self.prompt.focus()

    def save(self):
        choices = [c.get().strip() for c in self.choices]
        while choices and not choices[-1]:
            choices.pop()
        row = {"prompt": self.prompt.get("1.0", "end").strip(), "choices": choices, "key": self.key.get(),
               "file": self.topic.get(), "excerpt": self.excerpt.get("1.0", "end").strip()}
        try:
            name, count = self.add(self.name.get(), row)
        except DeckError as exc:
            self.message.configure(text=str(exc).split(": ", 1)[-1].capitalize(), fg=RED)
            return
        except OSError:
            self.message.configure(text="The question could not be saved.", fg=RED)
            return
        self.name.set(name)
        for field in (self.prompt, self.excerpt):
            field.delete("1.0", "end")
        for field in self.choices:
            field.delete(0, "end")
        self.key.set("")
        self.message.configure(text=f"Saved. {name} has {count} question{'s' if count != 1 else ''}.", fg=TEAL)
        self.prompt.focus()
        self.on_save(name)
