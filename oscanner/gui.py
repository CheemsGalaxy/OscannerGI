"""Small window: options, a Scan button and the progress. The scan runs in its own thread."""
from __future__ import annotations

import ctypes
import logging
import os
import queue
import shutil
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import cv2
import numpy as np

from . import __version__, session, ui_text
from .config import Config, app_dir

log = logging.getLogger(__name__)
CATEGORIES = ("artifacts", "weapons", "characters")
THEMES = {
    "light": dict(back="#f5f6f8", field="#ffffff", text="#1d2129", dim="#8a919e", line="#cdd2da",
                  button="#e6e9ee", hover="#d9dee6", accent="#2f6fde", on_accent="#ffffff"),
    "dark": dict(back="#1e2026", field="#2a2d35", text="#e8eaee", dim="#7d8492", line="#40454f",
                 button="#343842", hover="#414652", accent="#4f8cff", on_accent="#ffffff"),
}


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


def _check_box(size: int, fill: str, border: str, tick: str | None, back: str) -> tk.PhotoImage:
    """A check box with a real tick; Tk's own shows a cross."""
    big = size * 8  # drawn large and scaled down for smooth edges
    colour = lambda value: tuple(int(value[i:i + 2], 16) for i in (5, 3, 1))
    image = np.full((big, big, 3), colour(border), np.uint8)
    edge = big // size
    image[edge:-edge, edge:-edge] = colour(fill)
    if tick:
        points = np.array([[0.24, 0.52], [0.43, 0.70], [0.77, 0.32]]) * big
        cv2.polylines(image, [points.astype(np.int32)], False, colour(tick), big // 9, cv2.LINE_AA)
    image = cv2.resize(image, (size, size), interpolation=cv2.INTER_AREA)
    image = cv2.copyMakeBorder(image, 0, 0, 0, size // 2, cv2.BORDER_CONSTANT, value=colour(back))
    return tk.PhotoImage(data=cv2.imencode(".png", image)[1].tobytes())


class App:
    def __init__(self, root: tk.Tk, folder: Path) -> None:
        self.root, self.folder = root, folder
        self.config, problem = load_config(folder / "config.json")
        self.events: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.closing = False
        self.lines: list[str] = []  # as received, to show them again in the other language
        self._status: tuple[str, dict] = ("ready", {})
        self._labels: list[tuple[tk.Widget, str]] = []
        self.language = tk.StringVar(root, self.config.ui_language or ui_text.windows_language())
        self.theme = tk.StringVar(root, self.config.theme or ui_text.windows_theme())
        self._build()
        self._paint()
        self._translate()
        self._handler = _ToQueue(self.events)
        logging.getLogger().setLevel("INFO")
        logging.getLogger().addHandler(self._handler)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = lambda *error: log.error("Unexpected error", exc_info=error)
        if problem:
            log.warning(problem)
        self._poll()

    # ---- layout ----

    def _label(self, widget: tk.Widget, key: str) -> tk.Widget:
        """Remember which text belongs on a widget."""
        self._labels.append((widget, key))
        return widget

    def _build(self) -> None:
        self.root.title(f"Oscanner {__version__}")
        ttk.Style(self.root).theme_use("clam")  # the Windows look cannot be made dark
        frame = ttk.Frame(self.root, padding=12)
        frame.grid(sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(7, weight=1)

        top = ttk.Frame(frame)
        top.grid(sticky="ew", pady=(0, 10))
        top.columnconfigure(2, weight=1)
        self.switches: dict[str, ttk.Radiobutton] = {}
        for column, (value, name) in enumerate(ui_text.LANGUAGES.items()):
            self.switches[value] = ttk.Radiobutton(top, text=name, variable=self.language, value=value,
                                                   style="Switch.TRadiobutton", command=self._switched)
            self.switches[value].grid(row=0, column=column)
        for column, value in enumerate(THEMES, 3):
            self.switches[value] = self._label(ttk.Radiobutton(
                top, variable=self.theme, value=value, style="Switch.TRadiobutton",
                command=self._switched), value)
            self.switches[value].grid(row=0, column=column)
        self._label(ttk.Label(frame, justify="left"), "help").grid(row=1, sticky="w")

        what = self._label(ttk.LabelFrame(frame, padding=8), "what")
        what.grid(row=2, sticky="ew", pady=(10, 0))
        what.columnconfigure(1, weight=1)
        self.wanted = {name: tk.BooleanVar(self.root, getattr(self.config, f"scan_{name}"))
                       for name in CATEGORIES}
        self.rarity = {name: tk.StringVar(self.root, str(getattr(self.config, f"min_{name[:-1]}_rarity")))
                       for name in ("artifacts", "weapons")}
        self.inputs: list[ttk.Widget] = []
        for row, name in enumerate(CATEGORIES):
            box = self._label(ttk.Checkbutton(what, variable=self.wanted[name], command=self._refresh), name)
            box.grid(row=row, column=0, sticky="w", pady=1)
            self.inputs.append(box)
        self.menus = []
        for row, (name, key, choices) in enumerate((("artifacts", "stars", "345"),
                                                    ("weapons", "stars_weapons", "12345"))):
            self._label(ttk.Label(what), key).grid(row=row, column=1, sticky="e", padx=(24, 6))
            menu = ttk.Combobox(what, textvariable=self.rarity[name], values=list(choices), width=3,
                                state="readonly")
            menu.grid(row=row, column=2, pady=1)
            menu.bind("<<ComboboxSelected>>", lambda event: event.widget.selection_clear())
            self.menus.append(menu)
        self.inputs += self.menus

        names = self._label(ttk.LabelFrame(frame, padding=8), "names")
        names.grid(row=3, sticky="ew", pady=(10, 0))
        names.columnconfigure(1, weight=1)
        self.names = {}
        for row, (key, value) in enumerate((
                ("traveler_name", self.config.traveler_name),
                ("wanderer_name", self.config.wanderer_name),
                ("manekin_names", ", ".join(self.config.manekin_names)))):
            self.names[key] = tk.StringVar(self.root, value)
            self._label(ttk.Label(names), key).grid(row=row, column=0, sticky="w", padx=(0, 10))
            entry = ttk.Entry(names, textvariable=self.names[key])
            entry.grid(row=row, column=1, sticky="ew", pady=1)
            self.inputs.append(entry)
        self.update = tk.BooleanVar(self.root, self.config.auto_update)
        box = self._label(ttk.Checkbutton(frame, variable=self.update), "update")
        box.grid(row=4, sticky="w", pady=(10, 0))
        self.inputs.append(box)

        buttons = ttk.Frame(frame)
        buttons.grid(row=5, sticky="ew", pady=10)
        buttons.columnconfigure(0, weight=1)
        self.scan_button = self._label(ttk.Button(buttons, command=self.scan, style="Accent.TButton"), "scan")
        self.scan_button.grid(row=0, column=0, sticky="ew", ipady=4, padx=(0, 6))
        self.stop_button = self._label(ttk.Button(buttons, command=self.request_stop), "stop")
        self.stop_button.grid(row=0, column=1, sticky="ns", padx=(0, 6))
        self._label(ttk.Button(buttons, command=self.open_results), "results").grid(row=0, column=2, sticky="ns")

        state = ttk.Frame(frame)
        state.grid(row=6, sticky="ew")
        state.columnconfigure(0, weight=1)
        self.status = tk.StringVar(self.root)
        ttk.Label(state, textvariable=self.status, wraplength=self.root.winfo_fpixels("4.6i"),
                  font="TkHeadingFont").grid(sticky="w")
        self.bar = ttk.Progressbar(state)
        self.bar.grid(sticky="ew", pady=(4, 8))

        area = ttk.Frame(frame)
        area.grid(row=7, sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)
        self.text = tk.Text(area, width=68, height=8, wrap="word", state="disabled", font="TkDefaultFont",
                            relief="flat", padx=6, pady=4, highlightthickness=1)
        self.text.grid(sticky="nsew")
        scroll = ttk.Scrollbar(area, command=self.text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.text["yscrollcommand"] = scroll.set
        self._refresh()

    def _paint(self) -> None:
        """Colours of the chosen theme."""
        dark = self.theme.get() == "dark"
        c = THEMES["dark" if dark else "light"]
        style = ttk.Style(self.root)
        style.configure(".", background=c["back"], foreground=c["text"], bordercolor=c["line"],
                        lightcolor=c["back"], darkcolor=c["back"], troughcolor=c["field"],
                        focuscolor=c["accent"], selectbackground=c["accent"],
                        selectforeground=c["on_accent"], insertcolor=c["text"])
        style.map(".", foreground=[("disabled", c["dim"])])
        style.configure("TLabelframe", background=c["back"], bordercolor=c["line"])
        style.configure("TLabelframe.Label", background=c["back"], foreground=c["text"])
        for name in ("TCheckbutton", "TRadiobutton"):
            style.map(name, background=[("active", c["back"])])
        element = f"{self.theme.get()}.check"
        if element not in style.element_names():
            size = round(self.root.winfo_fpixels("12p"))
            boxes = [_check_box(size, *look, c["back"]) for look in (
                (c["field"], c["dim"], None), (c["back"], c["line"], c["dim"]),
                (c["back"], c["line"], None), (c["accent"], c["accent"], c["on_accent"]))]
            style.element_create(element, "image", boxes[0], ("disabled", "selected", boxes[1]),
                                 ("disabled", boxes[2]), ("selected", boxes[3]))
            main = self.root.nametowidget(".")
            main.check_boxes = [*getattr(main, "check_boxes", ()), *boxes]  # Tk needs them kept alive
        style.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            (element, {"side": "left", "sticky": ""}),
            ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                ("Checkbutton.label", {"sticky": "nswe"})]})]})])
        for name, back, text, over in (("TButton", c["button"], c["text"], c["hover"]),
                                       ("Accent.TButton", c["accent"], c["on_accent"], c["accent"])):
            style.configure(name, background=back, foreground=text, bordercolor=back, lightcolor=back,
                            darkcolor=back, padding=(12, 5))
            style.map(name, background=[("disabled", c["button"]), ("active", over)],
                      bordercolor=[("disabled", c["button"])], lightcolor=[("disabled", c["button"])],
                      darkcolor=[("disabled", c["button"])], foreground=[("disabled", c["dim"])])
        style.layout("Switch.TRadiobutton", [("Radiobutton.padding", {"sticky": "nswe", "children": [
            ("Radiobutton.label", {"sticky": "nswe"})]})])
        style.configure("Switch.TRadiobutton", background=c["button"], padding=(10, 4))
        style.map("Switch.TRadiobutton",
                  background=[("selected", c["accent"]), ("active", c["hover"])],
                  foreground=[("selected", c["on_accent"])])
        for name in ("TEntry", "TCombobox"):
            style.configure(name, fieldbackground=c["field"], foreground=c["text"], background=c["button"],
                            arrowcolor=c["text"], padding=3)
            style.map(name, fieldbackground=[("disabled", c["back"]), ("readonly", c["field"])],
                      foreground=[("disabled", c["dim"])], arrowcolor=[("disabled", c["dim"])],
                      bordercolor=[("focus", c["accent"])], lightcolor=[("focus", c["field"])],
                      selectbackground=[("readonly", c["field"])], selectforeground=[("readonly", c["text"])])
        style.configure("Vertical.TScrollbar", background=c["button"], arrowcolor=c["text"],
                        troughcolor=c["back"], bordercolor=c["back"])
        style.map("Vertical.TScrollbar", background=[("disabled", c["back"]), ("active", c["hover"])],
                  arrowcolor=[("disabled", c["back"])])
        style.configure("Horizontal.TProgressbar", background=c["accent"], bordercolor=c["line"],
                        lightcolor=c["accent"], darkcolor=c["accent"])
        self.root["background"] = c["back"]
        self.text.configure(background=c["field"], foreground=c["text"], insertbackground=c["text"],
                            selectbackground=c["accent"], selectforeground=c["on_accent"],
                            highlightbackground=c["line"], highlightcolor=c["line"])
        for menu in self.menus:  # the opened list is not a ttk widget
            popup = self.root.tk.call("ttk::combobox::PopdownWindow", menu)
            self.root.tk.call(f"{popup}.f.l", "configure", "-background", c["field"], "-foreground", c["text"],
                              "-selectbackground", c["accent"], "-selectforeground", c["on_accent"])
        self._dark_title_bar(dark)

    def _dark_title_bar(self, dark: bool) -> None:
        self.root.update_idletasks()
        window = ctypes.windll.user32.GetParent(ctypes.c_void_p(self.root.winfo_id()))
        value = ctypes.c_int(dark)
        for attribute in (20, 19):  # 19 before Windows 10 version 2004; neither on much older ones
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(window), attribute,
                                                          ctypes.byref(value), 4) == 0:
                break
        in_front = ctypes.windll.user32.GetForegroundWindow() == window
        for active in (not in_front, in_front):  # Windows 10 repaints the bar only on such a change
            ctypes.windll.user32.SendMessageW(ctypes.c_void_p(window), 0x86, active, 0)

    def _translate(self) -> None:
        language = self.language.get()
        for widget, key in self._labels:
            widget["text"] = ui_text.text(key, language)
        self._show(self._status[0], **self._status[1])
        self.text["state"] = "normal"
        self.text.delete("1.0", "end")
        self.text["state"] = "disabled"
        for line in self.lines:
            self._append(line)

    def _switched(self) -> None:
        """A switch was used: remember it without saving half-made changes to the other options."""
        self.config.ui_language, self.config.theme = self.language.get(), self.theme.get()
        self._paint()
        self._translate()
        self._save()

    def _show(self, key: str, **values) -> None:
        """Status line. Values are scan messages or numbers. The key 'message' shows one as it is."""
        self._status = (key, values)
        language = self.language.get()
        if key == "message":
            self.status.set(ui_text.translate(values["message"], language))
            return
        if "counts" in values:
            values = {**values, "counts": ", ".join(
                f"{count} {ui_text.translate(page, language)}" for page, count in values["counts"].items())
                or ui_text.text("nothing", language)}
        self.status.set(ui_text.text(key, language, **{
            name: ui_text.translate(str(value), language) if name in ("reason", "stage") else value
            for name, value in values.items()}))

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
        self.lines.clear()
        self._show("starting")
        self._translate()
        self._save()
        self.stop.clear()
        self.thread = threading.Thread(target=self._work, args=(config,), daemon=True)
        self._refresh()
        self.thread.start()

    def _save(self) -> None:
        try:
            self.config.save(self.folder / "config.json")
        except OSError as error:
            log.warning("The options could not be saved: %s", error)

    def _work(self, config: Config) -> None:
        try:
            outcome = session.run(config, self.folder / "output",
                                  lambda *step: self.events.put(("progress", *step)), self.stop.is_set)
        except Exception as error:  # such as a folder that cannot be written
            outcome = session.Outcome(error=f"Could not scan: {error}")
        self.events.put(("done", outcome))

    def request_stop(self) -> None:
        self.stop.set()
        self._show("stopping")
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
                self._show("message", message=message)
                self.root.bell()
                latest = None  # do not cover the request with older progress
        if latest and not self.stop.is_set():
            stage, done, total = latest
            self._show("progress_of" if total else "progress", stage=stage, done=done, total=total)
            self.bar.configure(maximum=total or 1, value=done if total else 0)

    def _write(self, line: str) -> None:
        self.lines.append(line)
        self._append(line)

    def _append(self, line: str) -> None:
        self.text["state"] = "normal"
        self.text.insert("end", ui_text.translate(line, self.language.get()) + "\n")
        self.text.see("end")
        self.text["state"] = "disabled"

    def _finished(self, outcome: session.Outcome) -> None:
        self.thread = None
        self._refresh()
        self.bar["value"] = 0
        if outcome.error:
            self._show("message", message=outcome.error)
        elif outcome.stopped:
            self._show("partial", reason=outcome.stopped, file=outcome.path.name)
        else:
            self._show("done_notes" if outcome.warnings else "done", counts=outcome.counts,
                       file=outcome.path.name, notes=len(outcome.warnings))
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
