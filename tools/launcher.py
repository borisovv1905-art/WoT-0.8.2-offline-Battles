"""Windows launcher for a trusted LAN. Runs separately from the Python 2 game."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import deploy

ROOT = Path(deploy.REPO)
MODES = {"Случайный бой": "random", "Тренировка": "training",
         "Кооператив": "coop", "Белый тигр": "white_tiger"}


def locate():
    candidates = [ROOT.parent / "WoT082"]
    if Path(deploy.TARGET_FILE).exists():
        candidates.insert(0, Path(deploy.read_target(None)))
    candidates.extend(Path(d + ":/Games/WoT082") for d in "DCEFG")
    return next((str(p) for p in candidates if (p / "WorldOfTanks.exe").exists()), "")


def install(game, host):
    client = deploy.check_game(str(game))
    if not host or ":" in host or any(ch.isspace() for ch in host):
        raise ValueError("Укажите IPv4 или имя компьютера без порта")
    backup = game / "offhangar_user" / "backups" / time.strftime("%Y%m%d-%H%M%S")
    backup.mkdir(parents=True)
    for folder in ("offhangar", "gui/mods/offhangar"):
        for name in deploy.CONFIG_NAMES:
            src = Path(client) / folder / name
            if src.exists():
                dest = backup / folder / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
    with (backup / "install.log").open("w", encoding="utf8") as log, contextlib.redirect_stdout(log):
        deploy.deploy(client, False, False)
        deploy.set_network(client, True, host, False)
    Path(deploy.TARGET_FILE).write_text(str(game), encoding="utf8")
    return backup


class Launcher:
    def __init__(self, win):
        self.win = win
        self.server = None
        self.room = {}
        self.modified = 0
        win.title("WoT Classic LAN   /   0.8.2")
        win.resizable(False, False)
        main = ttk.Frame(win, padding=18)
        main.pack(fill="both")
        self.game = tk.StringVar(value=locate())
        self.host = tk.StringVar(value="127.0.0.1")
        self.mode = tk.StringVar(value="Случайный бой")
        self.map = tk.StringVar()
        self.bots = [tk.IntVar(value=15), tk.IntVar(value=15)]
        self.status = tk.StringVar(value="Нажмите «В бой» в ангаре и вернитесь сюда через Alt+Tab.")
        self.info = tk.StringVar(value="Ожидаем подключение к серверу")
        self.tip = tk.StringVar()
        def row():
            frame = ttk.Frame(main)
            frame.pack(fill="x", pady=4)
            return frame

        def button(parent, label, fn):
            w = ttk.Button(parent, text=label, command=lambda: self.run(fn))
            w.pack(side="left", padx=3)
            return w

        line = row()
        ttk.Label(line, text="Папка игры").pack(side="left")
        ttk.Entry(line, textvariable=self.game, width=52).pack(side="left", padx=8)
        button(line, "Обзор", self.browse)
        line = row()
        ttk.Label(line, text="Сервер").pack(side="left")
        ttk.Entry(line, textvariable=self.host, width=20).pack(side="left", padx=8)
        button(line, "Проверить TCP", self.probe)
        button(line, "Запустить сервер", self.serve)
        button(line, "Установить LAN", self.setup)
        button(line, "Игра", self.play)
        ttk.Separator(row()).pack(fill="x")
        ttk.Label(row(), textvariable=self.info, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.listing = ttk.Treeview(row(), columns=("team", "name", "tank", "ready"), show="headings", height=10)
        for col, title, width in zip(self.listing["columns"], ("Команда", "Игрок", "Танк", "Готовность"), (85, 180, 210, 120)):
            self.listing.heading(col, text=title)
            self.listing.column(col, width=width)
        self.listing.pack(fill="x")
        line = row()
        choose = ttk.Combobox(line, textvariable=self.mode, values=list(MODES), state="readonly")
        choose.pack(side="left")
        choose.bind("<<ComboboxSelected>>", self.hint)
        self.maps = ttk.Combobox(line, textvariable=self.map, width=28, state="readonly")
        self.maps.pack(side="left", padx=5)
        for var in self.bots:
            ttk.Spinbox(line, from_=0, to=15, textvariable=var, width=4).pack(side="left")
        self.apply = button(line, "Применить", self.configure)
        ttk.Label(row(), textvariable=self.tip).pack(anchor="w")
        line = row()
        button(line, "Команда 1", lambda: self.send("team", team=1))
        button(line, "Команда 2", lambda: self.send("team", team=2))
        button(line, "Готов", lambda: self.send("ready", ready=True))
        button(line, "Не готов", lambda: self.send("ready", ready=False))
        self.start = button(line, "Начать бой", lambda: self.send("start"))
        self.hp = ttk.Progressbar(row(), maximum=15000)
        self.hp.pack(fill="x")
        ttk.Label(row(), textvariable=self.status, wraplength=600).pack(anchor="w")
        self.hint()
        self.poll()

    def hint(self, event=None):
        mode = MODES[self.mode.get()]
        if mode == "white_tiger":
            self.map.set("02_malinovka")
            self.bots[0].set(0)
            self.bots[1].set(1)
            self.tip.set("Малиновка • Т-34-85 против Tiger (P) • 15 000 HP • 750 урона • 15 с • без захвата")
        elif mode == "random":
            self.tip.set("Числа задают размер команд с учётом людей. Свободные места займут боты.")
        else:
            self.tip.set("Количество ботов в командах 1 и 2. В кооперативе все игроки в команде 1.")
            if event and mode == "coop":
                self.bots[0].set(0)
                self.bots[1].set(10)

    def browse(self):
        path = filedialog.askdirectory()
        if path:
            self.game.set(path)

    def run(self, fn):
        try:
            fn()
        except (Exception, SystemExit) as error:
            messagebox.showerror("WoT Classic LAN", str(error))

    def probe(self):
        with socket.create_connection((self.host.get().strip(), 28782), timeout=2):
            self.status.set("TCP 28782 доступен. Версию протокола проверит игровой клиент.")

    def serve(self):
        if self.server and self.server.poll() is None:
            raise ValueError("Сервер уже работает")
        self.server = subprocess.Popen([sys.executable, "lan_battle_server.py"], cwd=ROOT / "server",
                                       creationflags=subprocess.CREATE_NEW_CONSOLE)
        self.status.set("Сервер в отдельной консоли. Для остановки нажмите Ctrl+C в ней.")

    def setup(self):
        if messagebox.askokcancel("Установка", "Закройте игру. Обновить мод и сохранить копию настроек?"):
            backup = install(Path(self.game.get()), self.host.get().strip())
            self.status.set("Мод обновлён. Резервная копия настроек в " + str(backup))

    def play(self):
        folder = Path(self.game.get())
        deploy.check_game(str(folder))
        subprocess.Popen([str(folder / "WorldOfTanks.exe")], cwd=folder)
        self.status.set("Нажмите «В бой» в ангаре и вернитесь сюда через Alt+Tab.")

    def send(self, action, **options):
        if self.room.get("phase") != "waiting":
            raise ValueError("Сначала войдите в очередь из ангара")
        path = Path(self.game.get()) / "offhangar_user/lan-command.json"
        if path.exists():
            raise ValueError("Предыдущая команда ещё не прочитана игрой")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(options, action=action, session=self.room["session"])), encoding="ascii")
        os.replace(tmp, path)

    def configure(self):
        self.send("settings", mode=MODES[self.mode.get()], map=self.map.get(),
                  bots=[var.get() for var in self.bots])

    def poll(self):
        self.win.after(350, self.poll)
        path = Path(self.game.get()) / "offhangar_user/lan-state.json"
        try:
            stamp = path.stat().st_mtime_ns
            if stamp == self.modified:
                return
            room = json.loads(path.read_bytes())
        except (OSError, ValueError):
            return
        self.modified = stamp
        self.room = room
        waiting = room.get("phase") == "waiting"
        owner = waiting and room.get("owner") == room.get("me")
        for widget in (self.apply, self.start):
            widget.configure(state="normal" if owner else "disabled")
        self.listing.delete(*self.listing.get_children())
        players = room.get("players", [])
        for p in players:
            name = ("★ " if room.get("owner") == p["id"] else "") + p["name"]
            state = ("Готов" if p["ready"] else "Ожидает") if waiting else str(p["health"]) + " HP"
            self.listing.insert("", "end", values=(p["team"], name, p["vehicle"], state))
        self.hp["value"] = 0
        if waiting:
            self.info.set("Комната  •  %d игроков  •  %s" % (len(players), "Вы ведущий" if owner else "Вы участник"))
            self.maps["values"] = room["map_pool"]
            self.map.set(room["map"])
            self.mode.set(next(k for k, v in MODES.items() if v == room["mode"]))
            for var, value in zip(self.bots, room["bots"]):
                var.set(value)
            self.hint()
            self.status.set(room.get("status") or "После изменения состава и настроек всем нужно подтвердить готовность.")
        elif room.get("tiger"):
            tiger = room["tiger"]
            self.hp["value"] = tiger["hp"]
            self.info.set("Белый тигр   %s / 15 000 HP" % tiger["hp"])
            self.status.set("Ваш урон: %s    Живых союзников: %d    %s" % (
                tiger["damage"].get(str(room["me"]), 0), sum(p["alive"] for p in players),
                "Победила команда %s" % room["result"]["winner"] if room.get("result") else ""))
        else:
            self.info.set("Комната закрыта")
            self.status.set("Для следующего матча вернитесь в ангар и нажмите «В бой».")


if __name__ == "__main__":
    root = tk.Tk()
    Launcher(root)
    root.mainloop()
