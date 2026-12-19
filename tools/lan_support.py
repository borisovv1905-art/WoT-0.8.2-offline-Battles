"""Windows launcher for a trusted LAN. Runs separately from the Python 2 game."""
import contextlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time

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
    if not re.search(r'0\.8\.2(?!\d)', (game / "version.xml").read_text(encoding="utf8")):
        raise ValueError("Требуется клиент WoT 0.8.2")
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


PORT = 28782
CLIENT = ROOT / "offhangar/network/network_battle.py"


def version(path):
    code = path.read_text(encoding="utf8")
    protocol = re.search(r"^PROTOCOL_VERSION = (\d+)", code, re.M)
    build = re.search(r"^CLIENT_BUILD = ['\"]([^'\"]+)", code, re.M)
    if not protocol or not build:
        raise ValueError("Неизвестная версия клиента")
    return int(protocol[1]), build[1]


def saved_host(game):
    directory = game / deploy.CLIENT_SUBDIR / "gui/mods/offhangar"
    for name in deploy.CONFIG_NAMES:
        path = directory / name
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return data.get("network_server_host", ""), data.get("network_mode", False)
    return "", False


def route(host):
    if sys.platform != "win32":
        return ""
    ip = str(ipaddress.IPv4Address(socket.gethostbyname(host)))
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8\n"
              f"(Find-NetRoute -RemoteIPAddress '{ip}' | Select-Object -First 1).InterfaceAlias")
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                creationflags=subprocess.CREATE_NO_WINDOW,
                                capture_output=True, timeout=6, encoding="utf8", errors="replace")
        return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def probe(host, port=PORT):
    if not host or ":" in host or any(c.isspace() for c in host):
        raise ValueError("Укажите IPv4 или имя сервера без порта")
    started = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=2) as conn:
            elapsed = round((time.monotonic() - started) * 1000)
            conn.sendall(b'{"type":"status"}\n')
            with conn.makefile("rb") as stream:
                reply = json.loads(stream.readline(4096))
    except socket.gaierror:
        raise ValueError("Не удалось найти сервер. Проверьте адрес.")
    except TimeoutError:
        interface = route(host)
        detail = f" Маршрут Windows через {interface}." if interface else ""
        raise ValueError(f"Нет ответа от {host}:{port}.{detail} Проверьте VPN и порт.")
    except ConnectionRefusedError:
        raise ValueError(f"Нет сервера на {host}:{port}. Проверьте запуск у хоста.")
    except (ValueError, ConnectionResetError):
        raise ValueError("Порт доступен, но сервер не распознан. Проверьте версию.")
    if not isinstance(reply, dict) or reply.get("type") != "status":
        raise ValueError("TCP доступен. Для проверки сборки обновите сервер из проекта.")
    if (reply.get("protocol"), reply.get("client_build")) != version(CLIENT):
        raise ValueError("Разные версии клиента и сервера. Обновите сборку на обоих ПК.")
    return elapsed, reply


def start_server(address):
    ip = ipaddress.IPv4Address(address)
    if ip.is_unspecified or ip.is_multicast:
        raise ValueError("Выберите адрес сетевого интерфейса")
    log = ROOT / "server/launcher.log"
    with log.open("ab") as stream:
        return subprocess.Popen([sys.executable, "-u", "lan_battle_server.py",
                                 "--host", str(ip), "--no-firewall"],
                                cwd=ROOT / "server", stdout=stream, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def read_room(game):
    try:
        data = json.loads((game / "offhangar_user/lan-state.json").read_bytes())
        if not isinstance(data, dict) or not data.get("session"):
            return {}
        if abs(time.time() - float(data["timestamp"])) > 12:
            return {}
        if data.get("phase") == "waiting" and not data.get("players"):
            return {}
        return data
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def send_command(game, session, action, **options):
    current = read_room(game)
    phase = "hangar" if action == "rejoin" else "waiting"
    if not session or current.get("phase") != phase or current.get("session") != session:
        raise ValueError("Комната недоступна. Войдите в очередь из ангара.")
    path = game / "offhangar_user/lan-command.json"
    if path.exists():
        previous = json.loads(path.read_bytes())
        if previous.get("session") == session:
            raise ValueError("Подождите, игра обрабатывает предыдущую команду.")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(options, action=action, session=session, at=time.time())), encoding="ascii")
    os.replace(tmp, path)
