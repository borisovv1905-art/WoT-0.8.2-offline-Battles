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
import uuid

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


def installed_version(game):
    path = game / deploy.CLIENT_SUBDIR / "gui/mods/offhangar/network/network_battle.py"
    try:
        return version(path)[1]
    except (OSError, ValueError):
        return "не определена"


def server_status(host, port=PORT, timeout=2):
    if not host or ":" in host or any(c.isspace() for c in host):
        raise ValueError("Укажите IPv4 или имя сервера без порта")
    started = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout) as conn:
            elapsed = round((time.monotonic() - started) * 1000)
            conn.sendall(b'{"type":"status"}\n')
            with conn.makefile("rb") as stream:
                reply = json.loads(stream.readline(4096))
    except socket.gaierror:
        raise ValueError("Не удалось найти сервер. Проверьте адрес.")
    except TimeoutError:
        interface = route(host) if timeout >= 2 else ""
        detail = f" Маршрут Windows через {interface}." if interface else ""
        raise ValueError(f"Нет ответа от {host}:{port}.{detail} Проверьте VPN и порт.")
    except ConnectionRefusedError:
        raise ConnectionRefusedError(f"Нет сервера на {host}:{port}. Проверьте запуск у хоста.")
    except (ValueError, ConnectionResetError):
        raise ValueError("Порт доступен, но сервер не распознан. Проверьте версию.")
    if not isinstance(reply, dict) or reply.get("type") != "status":
        raise ValueError("TCP доступен. Для проверки сборки обновите сервер из проекта.")
    if (not isinstance(reply.get("client_build"), str) or type(reply.get("protocol")) is not int
            or type(reply.get("players")) is not int or reply.get("phase") not in ("waiting", "battle")):
        raise ValueError(f"Неполный ответ от {host}:{port}. Проверьте сборку сервера.")
    return elapsed, reply


def compatible(reply):
    protocol, build = version(CLIENT)
    if (reply["protocol"], reply["client_build"]) != (protocol, build):
        raise ValueError(f"Сервер {reply['client_build']} (протокол {reply['protocol']}), "
                         f"сборка лаунчера {build} ({protocol}). Обновите сборку или остановите старый сервер.")


def probe(host, port=PORT):
    result = server_status(host, port)
    compatible(result[1])
    return result


def port_available(address, port=PORT):
    # Only called for local IPv4 interfaces. A failed Windows TCP connection
    # may take over a second even when there is no listener.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((address, port))
        except OSError:
            return False
        return True


def existing_server(address, port=PORT):
    if port_available(address, port):
        return None
    try:
        return server_status(address, port, timeout=1.5)[1]
    except ConnectionRefusedError:
        return None
    except (OSError, ValueError) as error:
        raise ValueError(f"Адрес {address}:{port} занят или недоступен. {error}") from error


def stop_server(process):
    if process.stdin and not process.stdin.closed:
        process.stdin.close()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=3)


class ServerAlreadyRunning(ValueError):
    def __init__(self, address, port, status):
        self.status = status
        super().__init__(f"На {address}:{port} уже работает сервер {status['client_build']}.")


def start_server(address, port=PORT):
    ip = ipaddress.IPv4Address(address)
    if ip.is_unspecified or ip.is_multicast:
        raise ValueError("Выберите адрес сетевого интерфейса")
    existing = existing_server(str(ip), port)
    if existing:
        raise ServerAlreadyRunning(ip, port, existing)
    log = ROOT / "server/launcher.log"
    # Bypass the Windows venv redirector so the handle belongs to the server.
    python = getattr(sys, "_base_executable", None) or sys.executable
    instance = uuid.uuid4().hex
    with log.open("ab") as stream:
        process = subprocess.Popen([python, "-u", "lan_battle_server.py", "--host", str(ip),
                                    "--port", str(port), "--no-firewall", "--managed"],
                                   cwd=ROOT / "server", stdin=subprocess.PIPE, stdout=stream,
                                   stderr=subprocess.STDOUT, env=dict(os.environ, WOT_LAN_INSTANCE=instance),
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                if process.returncode == 98:
                    raise ValueError(f"Адрес {ip}:{port} занят или зарезервирован. Проверьте другое окно лаунчера.")
                raise ValueError(f"Сервер завершился с кодом {process.returncode}. См. server/launcher.log")
            try:
                latency, status = server_status(str(ip), port, timeout=1.5)
            except ConnectionRefusedError:
                time.sleep(0.1)
                continue
            except ValueError as error:
                raise ValueError(f"Порт {port} занят или не отвечает. {error}") from error
            if status.get("instance") != instance:
                raise ServerAlreadyRunning(ip, port, status)
            compatible(status)
            return process, latency, status
        raise ValueError("Сервер не ответил за 10 секунд. См. server/launcher.log")
    except BaseException:
        stop_server(process)
        raise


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
