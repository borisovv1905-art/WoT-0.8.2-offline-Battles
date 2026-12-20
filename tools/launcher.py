"""WoT Classic LAN desktop launcher. Game controls are exchanged via local JSON."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import sys
import zipfile

try:
    from PySide6.QtCore import Qt, QTimer, QSettings
    from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
    from PySide6.QtNetwork import QNetworkInterface
    from PySide6.QtWidgets import (
        QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
        QLineEdit, QListWidget, QMenu, QScrollArea, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget)
except ImportError:
    env_python = Path(__file__).resolve().parents[1] / ".venv/Scripts/python.exe"
    if env_python.exists() and env_python.resolve() != Path(sys.executable).resolve():
        sys.exit(subprocess.call([str(env_python), str(Path(__file__).resolve())]))
    raise SystemExit("Запустите LAN.bat или установите зависимости из tools/requirements.txt")

import deploy
import lan_support as lan
from match_history import History

MAP_NAMES = {
    "01_karelia": "Карелия", "02_malinovka": "Малиновка", "03_campania": "Пагорки",
    "04_himmelsdorf": "Химмельсдорф", "05_prohorovka": "Прохоровка",
    "06_ensk": "Энск", "07_lakeville": "Ласвилль", "08_ruinberg": "Руинберг",
    "10_hills": "Рудники", "11_murovanka": "Мурованка", "13_erlenberg": "Эрленберг",
    "14_siegfried_line": "Линия Зигфрида", "15_komarin": "Комарин", "17_munchen": "Вайдпарк",
    "18_cliff": "Утёс", "19_monastery": "Монастырь", "22_slough": "Топь",
    "23_westfeld": "Вестфилд", "28_desert": "Песчаная река", "29_el_hallouf": "Эль-Халлуф",
    "31_airfield": "Аэродром", "33_fjord": "Фьорды", "34_redshire": "Редшир",
    "35_steppes": "Степи", "36_fishing_bay": "Рыбацкая бухта", "37_caucasus": "Перевал",
    "38_mannerheim_line": "Линия Маннергейма", "39_crimea": "Южный берег",
    "42_north_america": "Порт", "44_north_america": "Лайв Окс",
    "45_north_america": "Хайвей", "47_canada_a": "Тихий берег", "51_asia": "Хребет Дракона",
}
ERRORS = {"invalid_target": "Игрок уже вышел из комнаты", "not_ready": "Подождите готовности всех игроков", "empty_team": "Одна команда пуста",
          "team_full": "В команде максимум 15 мест", "owner_only": "Доступно ведущему",
          "select_T-34-85": "Не удалось выдать Т-34-85. Проверьте версию мода.",
          "too_many_players": "Слишком много игроков для режима", "teams_locked": "Команды закреплены"}
STYLE = """
QWidget { color:#e5e8e7; font: 14px 'Segoe UI'; }
QWidget#root { background:#101518; }
QFrame#panel { background:#1a2125; border:1px solid #30393d; border-radius:10px; }
QLabel#brand { font: 800 21px 'Segoe UI'; letter-spacing:1px; }
QLabel#title { font:700 18px 'Segoe UI'; }
QLabel#map { font: 800 34px 'Segoe UI'; color:white; }
QLabel#tag { color:#ffc072; font:700 12px 'Segoe UI'; letter-spacing:1px; }
QLabel#sub { color:#a8b6bc; font-size:13px; }
QLabel#ok { color:#88daba; font-weight:600; }
QPushButton,QLineEdit,QComboBox,QSpinBox { background:#283237; padding:7px 10px;
 border:1px solid #414e54; border-radius:6px; min-height:20px; }
QPushButton { font-weight:600; }
QComboBox:disabled:editable {color:#e5e8e7;}
QPushButton:hover {background:#38454b;}
QPushButton:checked {background:#503b25; color:#ffbf76; border-color:#c58a45;}
QLineEdit,QSpinBox,QComboBox {background:#11181b; selection-background-color:#78512c;}
QPushButton#go:enabled { background:#ffaf58; color:#1e180e; border-color:#ffaf58; }
QPushButton#go:hover:enabled { background:#ffc482; }
QPushButton:disabled,QComboBox:disabled,QSpinBox:disabled {color:#829098; border-color:#313c41; background:#20292e;}
QListWidget {background:transparent; border:0; outline:none; }
QListWidget::item {padding:8px 1px; border-bottom:1px solid #30393d;}
QAbstractItemView {background:#20292e; selection-background-color:#35464e;}
QToolTip {color:#111;}
"""


def label(text, style="sub"):
    widget = QLabel(text)
    widget.setObjectName(style)
    widget.setTextFormat(Qt.PlainText)
    return widget


def button(text, callback, primary=False):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    widget.setCursor(Qt.PointingHandCursor)
    if primary:
        widget.setObjectName("go")
    return widget


def row(parent):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    parent.addLayout(layout)
    return layout


def panel(parent):
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(9)
    parent.addWidget(frame, 1)
    return layout


class Panorama(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(127)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 16)
        layout.addStretch()
        self.caption = label("КАРТА", "tag")
        self.title = label("", "map")
        layout.addWidget(self.caption)
        layout.addWidget(self.title)
        self.image = QPixmap()
        self.key = None

    def show_map(self, folder, name):
        if self.key == (folder, name):
            return
        self.key = folder, name
        self.title.setText(MAP_NAMES.get(name, name))
        self.image = QPixmap()
        try:
            with zipfile.ZipFile(folder / "res/packages/gui.pkg") as archive:
                self.image.loadFromData(archive.read("gui/maps/icons/map/screen/" + name + ".png"))
        except (KeyError, OSError, zipfile.BadZipFile):
            pass
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#344348"))
        if not self.image.isNull():
            scaled = self.image.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            painter.drawPixmap((self.width()-scaled.width())//2, (self.height()-scaled.height())//2, scaled)
        shade = QLinearGradient(0, 0, self.width(), 0)
        shade.setColorAt(0, QColor(10, 16, 20, 222))
        shade.setColorAt(1, QColor(10, 16, 20, 12))
        painter.fillRect(self.rect(), shade)
        painter.end()


class SquadList(QListWidget):
    """Drag only player IDs. The server owns both rosters."""
    def __init__(self, ui, team):
        super().__init__()
        self.ui, self.team = ui, team
        self.setDragDropMode(QListWidget.DragDrop)
        self.setDefaultDropAction(Qt.CopyAction)
        self.setDropIndicatorShown(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)

    def accepts(self, event):
        src = event.source()
        return (isinstance(src, SquadList) and src is not self and src.ui is self.ui
                and self.ui.can_move() and src.currentItem() is not None
                and src.currentItem().data(Qt.UserRole) is not None)

    def startDrag(self, actions):
        self.ui.dragging = True
        try:
            super().startDrag(Qt.CopyAction)
        finally:
            self.ui.dragging = False

    def dragEnterEvent(self, event):
        event.acceptProposedAction() if self.accepts(event) else event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if not self.accepts(event):
            event.ignore()
            return
        source = event.source()
        pid = source.currentItem().data(Qt.UserRole)
        event.setDropAction(Qt.CopyAction)
        event.accept()
        self.ui.move_player(pid, self.team)

    def menu(self, pos):
        item = self.itemAt(pos)
        if not item or not self.ui.leading() or item.data(Qt.UserRole) is None:
            return
        pid = item.data(Qt.UserRole)
        ui = self.ui
        session = ui.room.get("session")
        player = next((p for p in ui.room["players"] if p["id"] == pid), None)
        if not player:
            return
        menu = QMenu(self)
        menu.setStyleSheet("QMenu {background:#20292e;} QMenu::item {padding:7px 18px;} QMenu::item:selected {background:#42525c;}")
        move = menu.addAction("Перевести в другую команду")
        move.setEnabled(ui.can_move())
        transfer = menu.addAction("Передать ведущего")
        kick = menu.addAction("Исключить из комнаты")
        transfer.setEnabled(pid != ui.room["me"])
        kick.setEnabled(pid != ui.room["me"])
        choice = menu.exec(self.viewport().mapToGlobal(pos))
        if not choice or ui.room.get("session") != session or not ui.leading():
            return
        if choice == move:
            ui.move_player(pid, 3 - self.team)
            return
        verb = "Исключить игрока" if choice == kick else "Передать роль ведущего игроку"
        if QMessageBox.question(ui, "Управление комнатой", f"{verb} {player['name']}?") == QMessageBox.Yes:
            if ui.room.get("session") == session and ui.leading():
                ui.command("kick" if choice == kick else "transfer", target=pid)


class Launcher(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WoT Classic LAN   /   0.8.2")
        self.setObjectName("root")
        self.setStyleSheet(STYLE)
        available = self.screen().availableGeometry()
        self.resize(min(1050, available.width()-24), min(720, available.height()-48))
        self.settings = QSettings("WoTClassicLAN", "Launcher")
        self.room = {}
        self.server = None
        self.changing_server = False
        self.server_build = "—"
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = None
        self.dirty = False
        self.preset = self.read_preset()
        self.entered = None
        self.dragging = False
        viewport = QScrollArea()
        viewport.setFrameShape(QFrame.NoFrame)
        viewport.setStyleSheet("QScrollArea {background:#101518;}")
        viewport.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("root")
        viewport.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(viewport)
        main = QVBoxLayout(content)
        main.setContentsMargins(22, 16, 22, 18)
        main.setSpacing(10)
        top = row(main)
        top.addWidget(label("WoT  /  CLASSIC LAN", "brand"))
        top.addWidget(label("   0.8.2", "tag"))
        top.addStretch()
        self.connection = label("Сервер не проверен")
        top.addWidget(self.connection)
        top.addWidget(button("Статистика", self.open_history))
        body = row(main)
        body.setSpacing(16)
        left = panel(body)
        left.parentWidget().setFixedWidth(324)
        left.addWidget(label("Подключение", "title"))
        self.role = QComboBox()
        self.role.addItems(["Создать комнату", "Подключиться к другу"])
        left.addWidget(self.role)
        self.network = QComboBox()
        left.addWidget(self.network)
        self.network.currentIndexChanged.connect(self.choose_address)
        line = row(left)
        self.address = QComboBox()
        self.address.setEditable(True)
        self.address.setInsertPolicy(QComboBox.NoInsert)
        self.address.addItems(self.settings.value("history", [], type=list))
        self.address.setMinimumWidth(135)
        line.addWidget(self.address, 1)
        line.addWidget(button("Копировать", self.copy_address))
        self.serve = button("Запустить сервер", self.toggle_server)
        service = row(left)
        service.addWidget(self.serve)
        self.restart = button("Перезапустить", self.restart_server)
        self.restart.hide()
        service.addWidget(self.restart)
        self.verify = button("Проверить TCP и версию", self.check)
        left.addWidget(self.verify)
        self.versions = label("")
        self.versions.setWordWrap(True)
        self.versions.setTextInteractionFlags(Qt.TextSelectableByMouse)
        left.addWidget(self.versions)
        left.addWidget(label("Клиент игры", "title"))
        self.game = QLineEdit(lan.locate())
        self.game.setReadOnly(True)
        path = row(left)
        path.addWidget(self.game, 1)
        self.browse_button = button("Обзор", self.browse)
        path.addWidget(self.browse_button)
        left.addWidget(button("Установить / обновить LAN", self.setup))
        left.addStretch()
        self.note = label("")
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(58)
        left.addWidget(self.note)
        self.launch = button("Запустить игру", self.play_or_return, True)
        self.launch.setMinimumHeight(32)
        left.addWidget(self.launch)

        right = QVBoxLayout()
        right.setSpacing(6)
        body.addLayout(right, 2)
        self.banner = Panorama()
        right.addWidget(self.banner)
        self.modes = {}
        modes = row(right)
        for title, key in lan.MODES.items():
            item = button(title, lambda checked=False, m=key: self.select_mode(m))
            item.setCheckable(True)
            self.modes[key] = item
            modes.addWidget(item)
        self.mode = "random"
        options = row(right)
        self.maps = QComboBox()
        self.maps.setMinimumWidth(155)
        self.maps.currentIndexChanged.connect(self.edited)
        options.addWidget(self.maps, 1)
        self.count_label = label("Размер команд")
        options.addWidget(self.count_label)
        self.counts = []
        for i in range(2):
            spin = QSpinBox()
            spin.setRange(0, 15)
            spin.setFixedWidth(65)
            spin.setValue(15)
            spin.valueChanged.connect(self.edited)
            options.addWidget(spin)
            self.counts.append(spin)
        self.apply = button("Применить", self.configure)
        options.addWidget(self.apply)
        self.hint = label("")
        self.hint.setWordWrap(True)
        right.addWidget(self.hint)
        self.difficulty = label("Сложность ботов   ·   Задана модом", "sub")
        self.difficulty.setToolTip("Раздельная настройка сложности команд пока не поддерживается ИИ.")
        right.addWidget(self.difficulty)
        teams = row(right)
        right.setStretchFactor(teams, 1)
        self.teams = []
        for team in (1, 2):
            side = panel(teams)
            heading = label(f"Команда {team}", "title")
            side.addWidget(heading)
            roster = SquadList(self, team)
            roster.setMinimumHeight(88)
            side.addWidget(roster)
            join = button("Перейти сюда", lambda checked=False, t=team: self.command("team", team=t))
            side.addWidget(join)
            self.teams.append((heading, roster, join))
        self.status = label("")
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        actions = row(right)
        self.ready = button("Готов", self.toggle_ready)
        self.start = button("Начать бой", lambda: self.command("start"), True)
        for widget in (self.ready, self.start):
            widget.setMinimumHeight(30)
            actions.addWidget(widget, 1)

        self.discovery = QTimer(self)
        self.discovery.setSingleShot(True)
        self.discovery.timeout.connect(self.discover)
        self.role.currentIndexChanged.connect(self.choose_role)
        self.address.currentTextChanged.connect(self.address_changed)
        self.load_game()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(400)

    def open_history(self):
        dialog = History(self, self.folder(), MAP_NAMES)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    def read_preset(self):
        try:
            obj = json.loads(self.settings.value("match", "null"))
            if (isinstance(obj, dict) and obj.get("mode") in lan.MODES.values()
                    and obj.get("map") in MAP_NAMES and isinstance(obj.get("bots"), list)
                    and len(obj["bots"]) == 2 and all(type(n) is int and 0 <= n <= 15 for n in obj["bots"])):
                return {key: obj[key] for key in ("mode", "map", "bots")}
        except (TypeError, ValueError):
            pass
        return None

    def leading(self):
        return self.room.get("phase") == "waiting" and self.room.get("me") == self.room.get("owner")

    def planning(self):
        return self.role.currentIndex() == 0 and self.room.get("phase") in (None, "closed", "hangar")

    def can_move(self):
        return self.leading() and not self.dirty and self.room["mode"] not in ("coop", "white_tiger")

    def move_player(self, pid, team):
        if self.can_move():
            if pid == self.room["me"]:
                self.command("team", team=team)
            else:
                self.command("move", target=pid, team=team)

    def play_or_return(self):
        if self.planning() and self.dirty:
            self.configure()
        if self.room.get("phase") == "hangar":
            self.command("rejoin")
        else:
            self.play()

    def folder(self):
        return Path(self.game.text())

    def host(self):
        return self.address.currentText().strip()

    def load_game(self):
        try:
            saved, enabled = lan.saved_host(self.folder())
        except (ValueError, OSError) as error:
            self.note.setText(str(error))
            saved, enabled = "", False
        self.network.clear()
        self.network.addItem("На этом ПК", "127.0.0.1")
        for adapter in QNetworkInterface.allInterfaces():
            if not adapter.flags() & QNetworkInterface.IsUp or adapter.flags() & QNetworkInterface.IsLoopBack:
                continue
            for entry in adapter.addressEntries():
                if entry.ip().toIPv4Address() and not entry.ip().isLinkLocal():
                    name = adapter.humanReadableName()
                    ip = entry.ip().toString()
                    self.network.addItem(f"{name}  ·  {ip}", ip)
        self.network.addItem("Обновить список сетей", None)
        index = self.network.findData(saved)
        if index < 0:
            index = self.network.findText("Tailscale", Qt.MatchStartsWith)
        self.network.setCurrentIndex(max(index, 0))
        self.role.setCurrentIndex(int(bool(saved and self.network.findData(saved) < 0)))
        self.choose_role()
        if saved:
            self.address.setCurrentText(saved)
        self.note.setText("Адрес загружен из настроек игры." if enabled else "Выберите папку игры и установите LAN.")
        self.connection.setText("Сервер не проверен")
        self.room = {}
        self.render({})
        self.address_changed()

    def choose_address(self):
        if self.network.currentIndex() < 0:
            return
        if self.network.currentData() is None:
            self.load_game()
        elif self.role.currentIndex() == 0:
            self.address.setCurrentText(self.network.currentData())

    def choose_role(self):
        owner = self.role.currentIndex() == 0
        self.network.setVisible(owner)
        self.serve.setVisible(owner or self.server is not None)
        self.address.lineEdit().setReadOnly(owner)
        self.address.setEnabled(not owner)
        if owner:
            self.choose_address()
        else:
            self.address.setCurrentText(self.settings.value("guest", ""))
            self.address.lineEdit().setPlaceholderText("IP друга")

        if self.room.get("phase") in (None, "closed", "hangar"):
            self.render(self.room)

    def update_versions(self, server=None):
        if server is not None:
            self.server_build = server
        self.versions.setText(f"Клиент   {lan.installed_version(self.folder())}\nСервер   {self.server_build}")
        self.versions.setToolTip(f"Сборка лаунчера   {lan.version(lan.CLIENT)[1]}")

    def address_changed(self):
        self.connection.setText("Сервер не проверен")
        self.update_versions("—")
        self.discovery.start(300)

    def discover(self):
        host = self.network.currentData()
        if (not host or self.role.currentIndex() or self.server or self.job
                or host != self.host() or lan.port_available(host)):
            return

        def found(status):
            if not status or self.host() != host or self.role.currentIndex():
                return
            self.show_existing(status)

        self.background(lambda: lan.existing_server(host), found, "Проверяю занятый порт…")

    def show_existing(self, status):
        self.update_versions(status["client_build"])
        lan.compatible(status)
        self.connection.setText("Сервер уже доступен")
        if status["phase"] == "battle":
            self.note.setText("Бой уже идёт. Дождитесь окончания матча.")
        elif lan.installed_version(self.folder()) != status["client_build"]:
            self.connected_note(status)
        else:
            self.note.setText("Нажмите «Запустить игру». Сервер запущен вне этого окна, "
                              "повторный запуск не нужен.")

    def copy_address(self):
        QApplication.clipboard().setText(self.host())
        self.note.setText("Адрес скопирован.")

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, "Папка с WorldOfTanks.exe", self.game.text())
        if path:
            self.game.setText(path)
            self.load_game()

    def background(self, task, callback, message):
        if self.job:
            self.note.setText("Дождитесь окончания текущей операции.")
            return
        self.note.setText(message)
        self.browse_button.setEnabled(False)
        self.job = self.pool.submit(task), callback

    def check(self, play=False):
        host = self.host()
        folder = self.folder()

        def connected(result):
            if self.host() != host or self.folder() != folder:
                self.note.setText("Адрес изменился. Повторите проверку.")
                return
            latency, status = result
            self.update_versions(status["client_build"])
            lan.compatible(status)
            self.connection.setText(f"●   Сервер доступен    ·    TCP {latency} мс    ·    Протокол {status['protocol']}")
            history = self.settings.value("history", [], type=list)
            self.settings.setValue("history", [host] + [x for x in history if x != host][:5])
            if self.role.currentIndex() == 1:
                self.settings.setValue("guest", host)
            if status["phase"] == "battle":
                self.note.setText("Бой уже идёт. Дождитесь возврата игроков в ангар.")
                return
            self.connected_note(status)
            if play:
                self.prepare_game(folder, host)

        self.background(lambda: lan.server_status(host), connected, "Проверяю подключение и версию…")

    def connected_note(self, status):
        if lan.installed_version(self.folder()) != status["client_build"]:
            self.note.setText("Сервер доступен. Закройте игру и нажмите «Установить / обновить LAN».")
        else:
            self.note.setText(f"Версии совпадают. Игроков на сервере: {status['players']}.")

    def server_controls(self):
        active = self.server is not None
        self.serve.setText("Остановить" if active else "Запустить сервер")
        self.restart.setVisible(active)
        self.serve.setEnabled(not self.changing_server)
        self.restart.setEnabled(not self.changing_server)
        self.verify.setEnabled(not self.changing_server)
        self.network.setEnabled(not active and not self.changing_server)
        self.role.setEnabled(not active and not self.changing_server)
        self.browse_button.setEnabled(not active and not self.job)

    def restart_server(self):
        if self.server:
            self.toggle_server(restart=True)

    def toggle_server(self, checked=False, *, restart=False, closing=False):
        if self.job or self.changing_server:
            self.note.setText("Дождитесь окончания текущей операции.")
            return
        old = self.server
        host = self.network.currentData()
        if old:
            title = "Перезапустить сервер?" if restart else "Остановить сервер?"
            if QMessageBox.question(self, title, f"{title} Все игроки отключатся.",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        elif not host:
            self.note.setText("Выберите адрес сервера.")
            return

        def change():
            if old:
                lan.stop_server(old)
                if not restart:
                    return None
            try:
                return lan.start_server(host)
            except lan.ServerAlreadyRunning as existing:
                return None, 0, existing.status

        def finished(result):
            self.server = result[0] if result else None
            if result and self.server is None:
                self.show_existing(result[2])
            elif result:
                _, latency, status = result
                self.update_versions(status["client_build"])
                self.connection.setText(f"●   Сервер доступен    ·    TCP {latency} мс    ·    Протокол {status['protocol']}")
                self.connected_note(status)
            else:
                self.update_versions("—")
                self.connection.setText("Сервер остановлен")
                self.note.setText("Сервер остановлен.")
                if closing:
                    QTimer.singleShot(0, self.close)

        self.discovery.stop()
        self.changing_server = True
        message = "Перезапускаю сервер…" if restart else "Останавливаю сервер…" if old else "Запускаю сервер…"
        self.connection.setText(message)
        self.background(change, finished, message)
        self.server_controls()

    def setup(self, play=False):
        folder, host = self.folder(), self.host()
        if not self.game.text() or not host:
            self.note.setText("Выберите папку и адрес сервера.")
            return
        if QMessageBox.question(self, "Установка LAN", f"Закройте игру. Обновить мод в {folder} и записать адрес {host}?") != QMessageBox.Yes:
            return

        def installed(backup):
            self.update_versions()
            self.note.setText(f"Установлено. Настройки сохранены в backups/{backup.name}.")
            if play and folder == self.folder() and host == self.host():
                self.launch_game(folder)

        self.background(lambda: lan.install(folder, host), installed, "Сохраняю настройки и обновляю мод…")

    def play(self):
        self.check(play=True)

    def prepare_game(self, folder, host):
        client = Path(deploy.check_game(str(folder)))
        saved, enabled = lan.saved_host(folder)
        required = ("network/network_battle.py", "network/lan_waiting_room.py", "offline_battle.py")
        if not enabled or saved != host or any(
                not deploy.same_content(str(lan.CLIENT.parents[1] / rel),
                                        str(client / "gui/mods/offhangar" / rel))
                for rel in required):
            self.setup(play=True)
        else:
            self.launch_game(folder)

    def launch_game(self, folder):
        subprocess.Popen([str(folder / "WorldOfTanks.exe")], cwd=folder)
        self.note.setText("В ангаре нажмите «В бой!» и вернитесь сюда через Alt+Tab.")

    def command(self, action, **options):
        try:
            lan.send_command(self.folder(), self.room.get("session"), action, **options)
            self.status.setText("Команда отправлена в игру…")
            return True
        except (ValueError, OSError) as error:
            self.status.setText(str(error))
            return False

    def configure(self):
        options = dict(mode=self.mode, map=self.maps.currentData(),
                       bots=[spin.value() for spin in self.counts])
        if self.planning() or (self.leading() and self.command("settings", **options)):
            self.preset = options
            self.settings.setValue("match", json.dumps(options))
            self.dirty = False
            self.controls()
            if self.planning():
                self.status.setText("Сохранено. Войдите первым через «В бой!», чтобы применить настройки.")

    def toggle_ready(self):
        self.command("ready", ready=not self.me.get("ready", False))

    def select_mode(self, mode):
        self.mode = mode
        defaults = {"random": (15, 15), "training": (0, 0), "coop": (0, 10), "white_tiger": (0, 1)}
        for spin, value in zip(self.counts, defaults[mode]):
            spin.setValue(value)
        if mode == "white_tiger":
            self.maps.setCurrentIndex(self.maps.findData("02_malinovka"))
        self.edited()

    def edited(self):
        self.dirty = True
        self.controls()

    def controls(self):
        waiting = self.room.get("phase") == "waiting"
        owner = self.leading()
        edit = owner or self.planning()
        self.apply.setText("Сохранить" if self.planning() else "Применить")
        for _, roster, _ in self.teams:
            roster.setDragEnabled(self.can_move())
            roster.setAcceptDrops(self.can_move())
        tiger = self.mode == "white_tiger"
        for mode, widget in self.modes.items():
            widget.setEnabled(edit)
            widget.setChecked(mode == self.mode)
        self.maps.setEnabled(edit and not tiger)
        for spin in self.counts:
            spin.setEnabled(edit and not tiger)
        self.count_label.setText("Размер команд" if self.mode == "random" else "Боты  1 / 2")
        self.banner.show_map(self.folder(), self.maps.currentData() or "04_himmelsdorf")
        self.apply.setEnabled(edit and self.dirty)
        self.ready.setEnabled(waiting and not self.dirty)
        in_game = waiting or self.room.get("phase") == "battle"
        self.launch.setEnabled(not in_game and self.room.get("phase") != "joining")
        self.launch.setText("Игра запущена" if in_game else "Запустить игру")
        if self.room.get("phase") == "hangar":
            self.launch.setText("Вернуться в комнату")
        elif self.room.get("phase") == "joining":
            self.launch.setText("Входим в комнату…")
        self.difficulty.setVisible(not tiger and any(spin.value() for spin in self.counts))
        self.start.setEnabled(owner and not self.dirty and all(p["ready"] for p in self.room["players"]))
        self.hint.setText({
            "random": "Свободные места в обеих командах займут боты.",
            "training": "Выберите команды и число ботов. Для дуэли оставьте оба значения на нуле.",
            "coop": "Все игроки в первой команде. Добавьте противников во вторую.",
            "white_tiger": "Т-34-85 против Tiger (P)   •   15 000 HP   •   750 урона   •   15 с перезарядки",
        }[self.mode])
        if self.dirty and self.planning():
            self.status.setText("Нажмите «Сохранить» перед входом в комнату.")
        elif self.dirty:
            self.status.setText("Примените настройки. Всем игрокам нужно будет подтвердить готовность.")

    def render(self, data):
        previous = self.room
        self.room = data
        waiting = data.get("phase") == "waiting"
        players = data.get("players", [])
        self.me = next((p for p in players if p["id"] == data.get("me")), {})
        self.ready.setText("Снять готовность" if self.me.get("ready") else "Готов")
        entering = waiting and self.entered != data.get("session")
        if waiting:
            self.entered = data.get("session")
        if not self.leading() or entering or not self.dirty:
            options = self.preset if self.planning() and self.preset else data
            self.mode = options.get("mode", "random")
            self.maps.blockSignals(True)
            self.maps.clear()
            for key in data.get("map_pool", MAP_NAMES):
                self.maps.addItem(MAP_NAMES.get(key, key), key)
            if data.get("map") and self.maps.findData(data["map"]) < 0:
                self.maps.addItem(MAP_NAMES.get(data["map"], data["map"]), data["map"])
            self.maps.setCurrentIndex(max(0, self.maps.findData(options.get("map", "04_himmelsdorf"))))
            self.maps.blockSignals(False)
            for spin, value in zip(self.counts, options.get("bots", [15, 15])):
                spin.blockSignals(True)
                spin.setValue(value)
                spin.blockSignals(False)
            self.dirty = False
        for team, (title, roster, join) in enumerate(self.teams, 1):
            members = [p for p in players if p["team"] == team]
            title.setText(f"Команда {team}   ·   {len(members)}")
            roster.clear()
            for p in members:
                name = ("★ " if p["id"] == data.get("owner") else "") + p["name"]
                tank = p["vehicle"].split(":")[-1]
                state = "Готов" if p.get("ready") else "Ждёт"
                if not waiting:
                    state = f"{p['health']} HP"
                roster.addItem(f"{name}    ·    {tank}    ·    {state}")
                item = roster.item(roster.count()-1)
                item.setData(Qt.UserRole, p["id"])
                item.setData(Qt.UserRole + 1, item.text())
                item.setToolTip(item.text())
                if p.get("ready"):
                    item.setForeground(QColor("#89d9b5"))
            if not members:
                roster.addItem("Нет игроков")
            join.setText("Ваша команда" if self.me.get("team") == team else "Перейти сюда")
            join.setEnabled(waiting and self.me.get("team") != team and data["mode"] not in ("coop", "white_tiger"))
        self.banner.caption.setText("КОМНАТА   /   ВЫ ВЕДУЩИЙ" if waiting and data["owner"] == data["me"]
                                    else "КОМНАТА" if waiting else "ОБЗОР КАРТ")
        self.status.setText("После запуска игры нажмите «В бой!» в ангаре и вернитесь через Alt+Tab.")
        if waiting:
            if all(p["ready"] for p in players):
                self.status.setText("Все готовы. Ведущий может начать бой.")
            else:
                self.status.setText("Подтвердите готовность перед стартом." if not self.me.get("ready") else "Ждём остальных игроков.")
        if waiting:
            self.note.setText("★ Вы ведущий. Перетащите игрока в другую команду или нажмите на него правой кнопкой."
                              if self.leading() else "★ Ведущий меняет карту и запускает бой.")
            self.show_latency(data.get("latency", {}))
        elif previous.get("phase") == "waiting":
            self.note.setText("Комната ожидания закрыта.")
        if data.get("phase") == "battle":
            self.status.setText("Бой идёт")
            if data.get("tiger"):
                tiger = data["tiger"]
                damage = tiger["damage"].get(str(data["me"]), 0)
                self.status.setText(f"Белый тигр   {tiger['hp']} / 15 000 HP     •     Ваш урон {damage}")
            if data.get("result"):
                self.status.setText(self.status.text() + f"    •    Победила команда {data['result']['winner']}")
        if data.get("phase") == "battle":
            self.banner.caption.setText("БОЙ")
        if data.get("phase") == "hangar":
            self.status.setText("Выберите танк в ангаре и нажмите «Вернуться в комнату».")
        if self.planning():
            self.banner.caption.setText("ПОДГОТОВКА БОЯ")
            if data.get("phase") != "hangar":
                self.status.setText("Можно заранее выбрать карту и режим. Затем нажмите «В бой!» в ангаре.")
        self.controls()
        if (entering and self.leading() and self.preset and self.role.currentIndex() == 0
                and self.preset["map"] in data.get("map_pool", [])
                and any(data.get(k) != v for k, v in self.preset.items())):
            self.command("settings", **self.preset)
        if data.get("status"):
            code = data["status"].split(": ")[-1]
            self.status.setText(ERRORS.get(code, data["status"]))

    def show_latency(self, samples):
        for _, roster, _ in self.teams:
            for i in range(roster.count()):
                item = roster.item(i)
                pid = item.data(Qt.UserRole)
                if pid is not None:
                    ms = samples.get(str(pid))
                    txt = item.data(Qt.UserRole + 1)
                    item.setText(f"{ms} мс   ·   {txt}" if ms is not None else f"…   ·   {txt}")
                    item.setToolTip(item.text())

    def tick(self):
        if self.job and self.job[0].done():
            task, callback = self.job
            self.job = None
            changing = self.changing_server
            self.changing_server = False
            try:
                callback(task.result())
            except (Exception, SystemExit) as error:
                if changing and self.server and self.server.poll() is not None:
                    self.server = None
                if changing and task.exception() is not None:
                    self.update_versions("—")
                self.connection.setText("Ошибка управления сервером" if changing and task.exception() else "Проверьте настройки")
                self.note.setText(str(error))
            self.server_controls()
        if not self.changing_server and self.server and self.server.poll() is not None:
            code = self.server.returncode
            lan.stop_server(self.server)
            self.server = None
            self.server_controls()
            self.update_versions("—")
            self.connection.setText("Сервер остановлен")
            self.note.setText(f"Сервер завершился с кодом {code}. См. server/launcher.log")
        if self.dragging:
            return
        data = lan.read_room(self.folder())
        data.pop("timestamp", None)
        if data != self.room:
            if data.get("phase") == "waiting" and dict(self.room, latency=data.get("latency")) == data:
                self.room = data
                self.show_latency(data.get("latency", {}))
            else:
                self.render(data)

    def closeEvent(self, event):
        if self.job:
            self.note.setText("Дождитесь завершения текущей операции.")
            event.ignore()
            return
        if self.server:
            event.ignore()
            self.toggle_server(closing=True)
            return
        self.pool.shutdown(wait=False)
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Launcher()
    window.show()
    sys.exit(app.exec())
