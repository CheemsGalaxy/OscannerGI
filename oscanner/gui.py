"""Small window: options, a Scan button and the progress. The scan runs in its own thread."""
from __future__ import annotations

import logging
import os
import queue
import shutil
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import __version__, session
from .config import Config, app_dir

log = logging.getLogger(__name__)
CATEGORIES = ("artifacts", "weapons", "characters")
HELP = ("1.  In the game (English), open your bag and clear any filters.\n"
        "2.  Click Scan, then let go of the mouse.\n"
        "3.  When you hear a sound, open the character screen and let go again.\n"
        "F12 or moving the mouse stops the scan.")


class _ToQueue(logging.Handler):
    """Passes log lines to the window: only its own thread may touch the widgets."""

    def __init__(self, events: queue.Queue) -> None:
        super().__init__(logging.INFO)
        self._events = events

    def emit(self, record: logging.LogRecord) -> None:
        self._events.put(("log", record.getMessage(), getattr(record, "attention", False)))


def load_config(path: Path) -> tuple[Config, str]:
    """(options, problem). An unreadable file is kept as a copy, because saving replaces it."""
    try:
        return Config.load(path), ""
    except (ValueError, TypeError, AttributeError) as error:
        backup = path.with_name("config.broken.json")
        shutil.copy(path, backup)
        return Config(), f"config.json could not be read ({error}). Using defaults; copy: {backup.name}"


class App:
    def __init__(self, root: tk.Tk, folder: Path) -> None:
        self.root, self.folder = root, folder
        self.config, problem = load_config(folder / "config.json")
        self.events: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.closing = False
        self._build()
        self._handler = _ToQueue(self.events)
        logging.getLogger().setLevel("INFO")
        logging.getLogger().addHandler(self._handler)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = lambda *error: log.error("Unexpected error", exc_info=error)
        if problem:
            log.warning(problem)
        self._poll()

    # ---- layout ----

    def _build(self) -> None:
        self.root.title(f"Oscanner {__version__}")
        frame = ttk.Frame(self.root, padding=12)
        frame.grid(sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(6, weight=1)
        ttk.Label(frame, text=HELP, justify="left").grid(sticky="w")

        what = ttk.LabelFrame(frame, text="Scan", padding=8)
        what.grid(row=1, sticky="ew", pady=(10, 0))
        what.columnconfigure(1, weight=1)
        self.wanted = {name: tk.BooleanVar(self.root, getattr(self.config, f"scan_{name}"))
                       for name in CATEGORIES}
        self.rarity = {name: tk.StringVar(self.root, str(getattr(self.config, f"min_{name[:-1]}_rarity")))
                       for name in ("artifacts", "weapons")}
        self.inputs: list[ttk.Widget] = []
        for row, name in enumerate(CATEGORIES):
            box = ttk.Checkbutton(what, text=name.capitalize(), variable=self.wanted[name],
                                  command=self._refresh)
            box.grid(row=row, column=0, sticky="w", pady=1)
            self.inputs.append(box)
        for row, (name, text, choices) in enumerate((
                ("artifacts", "Minimum stars", "345"),
                ("weapons", "Minimum stars (equipped ones are always kept)", "12345"))):
            ttk.Label(what, text=text).grid(row=row, column=1, sticky="e", padx=(24, 6))
            menu = ttk.Combobox(what, textvariable=self.rarity[name], values=list(choices), width=3,
                                state="readonly")
            menu.grid(row=row, column=2)
            self.inputs.append(menu)

        names = ttk.LabelFrame(frame, text="Names in your game", padding=8)
        names.grid(row=2, sticky="ew", pady=(10, 0))
        names.columnconfigure(1, weight=1)
        self.names = {}
        for row, (key, text, value) in enumerate((
                ("traveler_name", "Traveler", self.config.traveler_name),
                ("wanderer_name", "Wanderer", self.config.wanderer_name),
                ("manekin_names", "Manekin, Manekina", ", ".join(self.config.manekin_names)))):
            self.names[key] = tk.StringVar(self.root, value)
            ttk.Label(names, text=text).grid(row=row, column=0, sticky="w", padx=(0, 10))
            entry = ttk.Entry(names, textvariable=self.names[key])
            entry.grid(row=row, column=1, sticky="ew", pady=1)
            self.inputs.append(entry)
        self.update = tk.BooleanVar(self.root, self.config.auto_update)
        box = ttk.Checkbutton(frame, text="Check online for new characters and items first",
                              variable=self.update)
        box.grid(row=3, sticky="w", pady=(10, 0))
        self.inputs.append(box)

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, sticky="ew", pady=10)
        buttons.columnconfigure(0, weight=1)
        self.scan_button = ttk.Button(buttons, text="Scan", command=self.scan)
        self.scan_button.grid(row=0, column=0, sticky="ew", ipady=6, padx=(0, 6))
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.request_stop, state="disabled")
        self.stop_button.grid(row=0, column=1, sticky="ns", padx=(0, 6))
        ttk.Button(buttons, text="Open results", command=self.open_results).grid(row=0, column=2, sticky="ns")

        state = ttk.Frame(frame)
        state.grid(row=5, sticky="ew")
        state.columnconfigure(0, weight=1)
        self.status = tk.StringVar(self.root, "Ready")
        ttk.Label(state, textvariable=self.status, wraplength=self.root.winfo_fpixels("4.6i"),
                  font="TkHeadingFont").grid(sticky="w")
        self.bar = ttk.Progressbar(state)
        self.bar.grid(sticky="ew", pady=(4, 8))

        area = ttk.Frame(frame)
        area.grid(row=6, sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        self.text = tk.Text(area, width=68, height=8, wrap="word", state="disabled", font="TkDefaultFont")
        self.text.grid(sticky="nsew")
        scroll = ttk.Scrollbar(area, command=self.text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.text["yscrollcommand"] = scroll.set
        self._refresh()

    def _refresh(self) -> None:
        busy = self.thread is not None
        for widget in self.inputs:
            normal = "readonly" if isinstance(widget, ttk.Combobox) else "normal"
            widget["state"] = "disabled" if busy else normal
        ready = not busy and any(v.get() for v in self.wanted.values())
        self.scan_button["state"] = "normal" if ready else "disabled"
        self.stop_button["state"] = "normal" if busy else "disabled"

    # ---- actions ----

    def read_options(self) -> Config:
        for name in CATEGORIES:
            setattr(self.config, f"scan_{name}", self.wanted[name].get())
        for name, value in self.rarity.items():
            setattr(self.config, f"min_{name[:-1]}_rarity", int(value.get()))
        for key in ("traveler_name", "wanderer_name"):  # an empty box means the usual name
            setattr(self.config, key, self.names[key].get().strip() or getattr(Config(), key))
        self.config.manekin_names = [n.strip() for n in self.names["manekin_names"].get().split(",")
                                     if n.strip()]
        self.config.auto_update = self.update.get()
        return self.config

    def scan(self) -> None:
        config = self.read_options()
        self.text["state"] = "normal"
        self.text.delete("1.0", "end")
        self.text["state"] = "disabled"
        try:
            config.save(self.folder / "config.json")
        except OSError as error:
            log.warning("The options could not be saved: %s", error)
        self.stop.clear()
        self.status.set("Starting...")
        self.thread = threading.Thread(target=self._work, args=(config,), daemon=True)
        self._refresh()
        self.thread.start()

    def _work(self, config: Config) -> None:
        try:
            outcome = session.run(config, self.folder / "output",
                                  lambda *step: self.events.put(("progress", *step)), self.stop.is_set)
        except Exception as error:  # such as a folder that cannot be written
            outcome = session.Outcome(error=f"Could not scan: {error}")
        self.events.put(("done", outcome))

    def request_stop(self) -> None:
        self.stop.set()
        self.status.set("Stopping...")
        self.stop_button["state"] = "disabled"

    def open_results(self) -> None:
        folder = self.folder / "output"
        folder.mkdir(exist_ok=True)
        os.startfile(folder)

    def close(self) -> None:
        """Let a running scan stop first, so the mouse button is never left pressed."""
        if self.thread is None or self.closing:
            self.root.after_cancel(self._timer)
            logging.getLogger().removeHandler(self._handler)
            self.root.destroy()
            return
        self.closing = True
        self.request_stop()

    # ---- events from the scan ----

    def _poll(self) -> None:
        self._timer = self.root.after(100, self._poll)
        latest = None  # only the newest progress is drawn
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "progress":
                latest = data
                continue
            if kind == "done":
                self._finished(*data)
                if self.closing:
                    self.thread = None
                    return self.close()
                latest = None
                continue
            message, attention = data
            self._write(message)
            if attention:
                self.status.set(message)
                self.root.bell()
                latest = None  # do not cover the request with older progress
        if latest and not self.stop.is_set():
            stage, done, total = latest
            self.status.set(f"{stage}: {done}{f' of {total}' if total else ''}")
            self.bar.configure(maximum=total or 1, value=done if total else 0)

    def _write(self, line: str) -> None:
        self.text["state"] = "normal"
        self.text.insert("end", line + "\n")
        self.text.see("end")
        self.text["state"] = "disabled"

    def _finished(self, outcome: session.Outcome) -> None:
        self.thread = None
        self._refresh()
        self.bar["value"] = 0
        if outcome.error:
            self.status.set(outcome.error)
        else:
            counts = ", ".join(f"{n} {page}" for page, n in outcome.counts.items()) or "nothing"
            if outcome.stopped:
                text = f"Stopped early ({outcome.stopped}). Do not import {outcome.path.name}: it is incomplete."
            else:
                text = f"Done: {counts} saved to {outcome.path.name}"
                if outcome.warnings:
                    text += f". {len(outcome.warnings)} notes to check below."
            self.status.set(text)
        self.root.bell()
        self.root.lift()


def main() -> int:
    from .capture import use_real_pixels
    use_real_pixels()  # before the window exists, or it would change size during the first scan
    root = tk.Tk()
    App(root, app_dir())
    root.update_idletasks()
    root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
    root.mainloop()
    return 0
