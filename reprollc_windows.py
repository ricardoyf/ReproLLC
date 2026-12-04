"""ReproLLC para Windows: catálogo de clips y reproducción en mpv/mpv.net."""
from __future__ import annotations

from datetime import date
import json
import os
from pathlib import Path
import queue
import random
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from indice_windows import IndexPanel
import reproLLC_pc as player


VERSION = "1.4"
DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ReproLLC"
CONFIG = DATA / "ventana.json"
DATE = re.compile(r"^(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})")


def clip_year(path, root):
    if path.suffix.lower() not in player.VIDEO_EXTS:
        return None
    match = DATE.match(path.name)
    year = 0  # Los cortes antiguos sin fecha siguen disponibles en «Todos».
    if match:
        try:
            year = date(*map(int, match.groups())).year
        except ValueError:
            pass
    if player.is_fragment(path) or (year and "llc" in path.stem.lower()):
        return year
    return None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"ReproLLC {VERSION} · Windows")
        frame = ttk.Frame(self, padding=16)
        frame.grid(sticky="nsew")
        try:
            saved = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.source = tk.StringVar(value=saved.get("source", str(Path(__file__).resolve().parent)))
        self.events = queue.Queue()
        ttk.Label(frame, text="Biblioteca de clips LLC", font=("Segoe UI", 15, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Carpeta de vídeos o ruta de red").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.entry = ttk.Entry(frame, textvariable=self.source, width=58)
        self.entry.grid(row=2, column=0)
        self.browse = ttk.Button(frame, text="Examinar…", command=self.choose)
        self.browse.grid(row=2, column=1, padx=4)
        self.index = IndexPanel(frame, self.source, DATA / "indices", clip_year, self.lock_controls)
        self.index.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(12, 4))
        options = ttk.Frame(frame)
        options.grid(row=4, column=0, columnspan=2, sticky="w")
        self.first = tk.StringVar(value=saved.get("first", ""))
        self.last = tk.StringVar(value=saved.get("last", ""))
        for label, variable in (("Desde", self.first), ("hasta", self.last)):
            ttk.Label(options, text=label).pack(side="left", padx=3)
            ttk.Entry(options, textvariable=variable, width=6).pack(side="left")
        ttk.Label(options, text="(vacíos = todos los años)").pack(side="left", padx=5)
        self.shuffle = tk.BooleanVar(value=saved.get("shuffle", False))
        ttk.Checkbutton(frame, text="Orden aleatorio", variable=self.shuffle).grid(row=5, column=0, sticky="w")
        self.play = ttk.Button(frame, text="Reproducir", command=self.start)
        self.play.grid(row=6, column=0, columnspan=2, sticky="ew", pady=6)
        self.status = ttk.Label(frame, text="Preparado.")
        self.status.grid(row=7, column=0, columnspan=2, sticky="w")

    def choose(self):
        folder = filedialog.askdirectory(parent=self, title="Biblioteca de vídeos", mustexist=True)
        if folder:
            self.source.set(folder)

    def lock_controls(self, busy):
        for widget in (self.entry, self.browse, self.play):
            widget.config(state="disabled" if busy else "normal")
        if busy:
            self.index.all_button.config(state="disabled")
            self.index.folder_button.config(state="disabled")
        else:
            self.index.refresh()
            try:
                DATA.mkdir(parents=True, exist_ok=True)
                CONFIG.write_text(json.dumps(dict(source=self.source.get(), first=self.first.get(),
                                                  last=self.last.get(), shuffle=self.shuffle.get())), encoding="utf-8")
            except OSError as exc:
                messagebox.showwarning("Preferencias", str(exc), parent=self)

    def start(self):
        try:
            catalog = self.index.catalog()
            first, last = self.first.get().strip(), self.last.get().strip()
            if first or last:
                first, last = int(first or 1), int(last or 9999)
                if not 1 <= first <= last <= 9999:
                    raise ValueError("Revisa el intervalo de años.")
            else:
                first = last = None
        except ValueError as exc:
            messagebox.showerror("ReproLLC", f"Revisa la carpeta y los años. {exc}", parent=self)
            return
        shuffle = self.shuffle.get()
        self.lock_controls(True)
        self.status.config(text="Preparando la reproducción…")
        def worker():
            try:
                executable = player.find_player()
                if not executable:
                    raise ValueError("Instala mpv o mpv.net en el equipo.")
                if not catalog.root.is_dir():
                    raise ValueError("La carpeta de vídeos no está disponible.")
                if catalog.summary() is None:
                    catalog.update()
                videos = catalog.files(first, last)
                if not videos:
                    raise ValueError("No hay clips en esta selección. Revisa los años o actualiza el índice.")
                if shuffle:
                    random.shuffle(videos)
                else:
                    videos.sort(key=lambda p: (p.name.casefold(), str(p.parent).casefold()))
                player.play_videos(executable, videos)
                self.events.put((True, f"Reproduciendo {len(videos)} clips."))
            except Exception as exc:
                self.events.put((False, str(exc)))
        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self.finish_play)

    def finish_play(self):
        try:
            ok, detail = self.events.get_nowait()
        except queue.Empty:
            self.after(100, self.finish_play)
            return
        self.lock_controls(False)
        self.status.config(text=detail)
        if not ok:
            messagebox.showerror("ReproLLC", detail, parent=self)


if __name__ == "__main__":
    App().mainloop()
