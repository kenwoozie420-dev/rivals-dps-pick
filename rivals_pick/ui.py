"""Tkinter desktop window: click enemy heroes and bans, get DPS suggestions.

Everything is entered by hand. The app never reads the game's memory,
network traffic or screen, so it can't trip anti-cheat.
"""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk

from . import data_store, engine, scraper

ROLES = [("vanguard", "Vanguards"), ("duelist", "Duelists"), ("strategist", "Strategists")]
MODES = {"enemy": ("Enemy team", "#c0392b", 6), "ban": ("Banned", "#555555", 8), "ally": ("My team", "#2471a3", 5)}
GRID_COLS = 5


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Rivals DPS Pick")
        root.geometry("1250x720")
        root.minsize(1000, 600)
        self.dir = data_store.user_dir()
        self.heroes = data_store.load_heroes(self.dir)
        self.by_slug = {h["slug"]: h for h in self.heroes}
        self.snapshot = data_store.load_snapshot()
        self.meta = self.snapshot
        self.picks: dict[str, list[str]] = {m: [] for m in MODES}
        self.mode = tk.StringVar(value="enemy")
        self.filter = tk.StringVar()
        self.on_top = tk.BooleanVar(value=False)
        self.weight = tk.DoubleVar(value=1.5)
        self.role = tk.StringVar(value="duelist")
        self.status = tk.StringVar(value="Loading meta...")
        self.buttons: dict[str, tk.Button] = {}
        self._build()
        self.refresh_meta(force=False)
        self.update_results()

    # ---------- layout ----------
    def _build(self):
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill="x")
        ttk.Label(top, textvariable=self.status).pack(side="left")
        ttk.Checkbutton(top, text="Always on top", variable=self.on_top,
                        command=lambda: self.root.attributes("-topmost", self.on_top.get())).pack(side="right")
        ttk.Button(top, text="Update meta", command=lambda: self.refresh_meta(force=True)).pack(side="right", padx=4)
        ttk.Button(top, text="New match (Ctrl+R)", command=self.clear).pack(side="right", padx=4)
        self.root.bind("<Control-r>", lambda _e: self.clear())

        body = ttk.Frame(self.root, padding=6)
        body.pack(fill="both", expand=True)
        right = ttk.Frame(body, width=400)
        right.pack(side="right", fill="y", padx=(8, 0))
        right.pack_propagate(False)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)

        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=(0, 4))
        ttk.Label(bar, text="Clicking adds to:").pack(side="left")
        for key, (label, _c, _n) in MODES.items():
            ttk.Radiobutton(bar, text=label, value=key, variable=self.mode).pack(side="left", padx=4)
        ttk.Label(bar, text="  Search:").pack(side="left")
        entry = ttk.Entry(bar, textvariable=self.filter, width=14)
        entry.pack(side="left")
        self.filter.trace_add("write", lambda *_: self._apply_filter())

        for role, title in ROLES:
            box = ttk.LabelFrame(left, text=title, padding=4)
            box.pack(fill="x", pady=3)
            members = sorted((h for h in self.heroes if h["role"] == role), key=lambda h: h["name"])
            for i, h in enumerate(members):
                b = tk.Button(box, text=h["name"], width=15, relief="groove",
                              command=lambda s=h["slug"]: self.toggle(s))
                b.grid(row=i // GRID_COLS, column=i % GRID_COLS, padx=1, pady=1, sticky="ew")
                self.buttons[h["slug"]] = b
        self.default_bg = next(iter(self.buttons.values())).cget("bg")

        self.lists: dict[str, ttk.Label] = {}
        for key, (label, color, _n) in MODES.items():
            f = ttk.LabelFrame(right, text=label, padding=4)
            f.pack(fill="x", pady=2)
            lab = tk.Label(f, text="-", fg=color, justify="left", anchor="w", wraplength=380)
            lab.pack(fill="x")
            self.lists[key] = lab

        res = ttk.LabelFrame(right, text="Suggestions", padding=4)
        res.pack(fill="both", expand=True, pady=4)
        rb = ttk.Frame(res)
        rb.pack(fill="x")
        for value, text in (("duelist", "DPS"), ("vanguard", "Tank"), ("strategist", "Support")):
            ttk.Radiobutton(rb, text=text, value=value, variable=self.role,
                            command=self.update_results).pack(side="left")
        wf = ttk.Frame(res)
        wf.pack(fill="x", pady=2)
        ttk.Label(wf, text="Meta").pack(side="left")
        ttk.Scale(wf, from_=0.0, to=3.0, variable=self.weight,
                  command=lambda _v: self.update_results()).pack(side="left", fill="x", expand=True)
        ttk.Label(wf, text="Counters").pack(side="left")
        self.comp = ttk.Label(res, text="", font=("Segoe UI", 9, "italic"))
        self.comp.pack(fill="x")
        self.out = tk.Text(res, height=18, width=44, wrap="word", relief="flat")
        self.out.pack(fill="both", expand=True)
        self.out.tag_configure("name", font=("Segoe UI", 11, "bold"))
        self.out.tag_configure("dim", foreground="#666666")

        ttk.Label(self.root, padding=(6, 0, 6, 6), foreground="#777777",
                  text="Manual input only: this app does not read the game. Meta data: rivalsdata.com "
                       "(not affiliated with NetEase or Marvel).").pack(fill="x")

    # ---------- actions ----------
    def toggle(self, slug: str):
        mode = self.mode.get()
        current = self.picks[mode]
        if slug in current:
            current.remove(slug)
        else:
            # A banned hero can't be on either team; both teams can share a hero.
            others = ("enemy", "ally") if mode == "ban" else ("ban",)
            for key in others:
                if slug in self.picks[key]:
                    self.picks[key].remove(slug)
            if len(current) >= MODES[mode][2]:
                current.pop(0)
            current.append(slug)
        self._redraw()

    def clear(self):
        for v in self.picks.values():
            v.clear()
        self._redraw()

    def _redraw(self):
        for slug, b in self.buttons.items():
            color = None
            for key, (_l, c, _n) in MODES.items():
                if slug in self.picks[key]:
                    color = c
            b.configure(bg=color or self.default_bg, fg="white" if color else "black")
        for key, lab in self.lists.items():
            names = [self.by_slug[s]["name"] for s in self.picks[key]]
            lab.configure(text=", ".join(names) or "-")
        self.update_results()

    def _apply_filter(self):
        q = self.filter.get().strip().lower()
        for slug, b in self.buttons.items():
            match = not q or q in self.by_slug[slug]["name"].lower()
            b.configure(state="normal" if match else "disabled")

    def update_results(self):
        enemies = [self.by_slug[s] for s in self.picks["enemy"]]
        self.comp.configure(text=engine.describe_comp(enemies))
        results = engine.suggest(self.heroes, self.meta, self.picks["enemy"], self.picks["ban"],
                                 self.picks["ally"], role=self.role.get(),
                                 counter_weight=self.weight.get(), top=5)
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        for i, s in enumerate(results, 1):
            self.out.insert("end", f"{i}. {s.name}", "name")
            self.out.insert("end", f"   score {s.score:+.2f}\n", "dim")
            self.out.insert("end", "   " + "; ".join(s.reasons) + "\n")
            if s.confidence == "low":
                self.out.insert("end", "   (matchup data is a rough guess)\n", "dim")
        self.out.configure(state="disabled")

    def refresh_meta(self, force: bool):
        self.status.set("Updating meta...")

        def work():
            meta, msg = scraper.get_meta(self.dir / "meta_cache.json", self.snapshot, force=force)
            self.root.after(0, lambda: self._meta_ready(meta, msg))

        threading.Thread(target=work, daemon=True).start()

    def _meta_ready(self, meta: dict, msg: str):
        self.meta = meta
        self.status.set(msg)
        self.update_results()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
