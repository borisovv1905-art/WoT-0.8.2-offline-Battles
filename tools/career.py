"""Local career analytics and post-match views for the LAN launcher."""
from collections import Counter
from PySide6.QtCore import QPointF, Qt, QSettings, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
    QAbstractItemView, QGridLayout, QFrame)


def participants(r):
    rows = r.get("participants")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 30:
        return []
    seen = set()
    for p in rows:
        if (not isinstance(p, dict) or p.get("team") not in (1, 2)
                or any(type(p.get(key)) is not int or not 0 <= p[key] <= 10**10
                       for key in ("id", "damage", "kills"))
                or any(type(p.get(key)) is not bool for key in ("bot", "left"))
                or p.get("survived") not in (None, True, False)
                or any(not isinstance(p.get(key), str) or len(p[key]) > 64 for key in ("vehicle", "name"))):
            return []
        key = p["bot"], p["id"]
        if key in seen:
            return []
        seen.add(key)
    return rows if type(r.get("player_id")) is int and (False, r["player_id"]) in seen else []


def leaders(rows):
    active = [p for p in rows if not p["bot"] and not p["left"] and p["damage"]]
    best = max(((p["damage"], p["kills"]) for p in active), default=None)
    return [p for p in active if (p["damage"], p["kills"]) == best]


def career(rows):
    streak = best = 0
    for r in rows:
        streak = streak + 1 if r["winner"] == r["team"] else 0
        best = max(best, streak)
    counts = Counter(r["vehicle"] for r in rows)
    return dict(damage=max((r["damage"] for r in rows), default=0),
                kills=max((r["kills"] for r in rows), default=0), streak=best,
                favorite=counts.most_common(1)[0][0].split(":")[-1] if counts else "—",
                mvp=sum(any(p["id"] == r["player_id"] for p in leaders(participants(r))) for r in rows if r.get("source") != "local"))


def achievements(rows, info):
    return [
        ("Первый шаг", "Завершить бой", bool(rows)),
        ("На острие", "Уничтожить 3 машины за бой", info["kills"] >= 3),
        ("Тяжёлый удар", "Нанести 3 000 урона за бой", info["damage"] >= 3000),
        ("Три подряд", "Победить в 3 боях подряд", info["streak"] >= 3),
        ("Охотник", "Победить Белого тигра", any(r["mode"] == "white_tiger"
            and r["winner"] == r["team"] for r in rows)),
        ("Лучший в бою", "Получить MVP", info["mvp"] > 0)]


def trend(rows):
    # History arrives newest first. Each point looks back at most ten battles.
    points = []
    for i in reversed(range(len(rows))):
        group = rows[i:i+10]
        shots = sum(r["shots"] for r in group)
        points.append((sum(r["damage"] for r in group) / len(group),
                       100 * sum(r["hits"] for r in group) / shots if shots else None,
                       100 * sum(r["team"] == r["winner"] for r in group) / len(group)))
    return points


def text_label(text, style=""):
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setObjectName(style)
    label.setWordWrap(True)
    return label


class Graph(QWidget):
    def __init__(self):
        super().__init__()
        self.points = []
        self.setMinimumHeight(208)
        self.setMouseTracking(True)
        self.cursor_index = None

    def mouseMoveEvent(self, event):
        count = len(self.points)
        ratio = (event.position().x() - 200) / max(1, self.width() - 226)
        self.cursor_index = max(0, min(count-1, round(ratio*(count-1))))
        self.update()

    def leaveEvent(self, event):
        self.cursor_index = None
        self.update()

    def paintEvent(self, event):
        if not self.points:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        count = len(self.points)
        index = min(self.cursor_index, count-1) if self.cursor_index is not None else count-1
        step = (self.width()-226) / max(count-1, 1)
        x = lambda i: 200 + step * i
        height = (self.height()-26)/3
        for j, (title, color) in enumerate((("Средний урон", "#ffb767"),
                ("Точность", "#75cafa"), ("Победы", "#89d9b5"))):
            y = height*j
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#1a2227"))
            painter.drawRoundedRect(QRectF(0, y, self.width(), height-6), 7, 7)
            painter.setPen(QColor("#b6c4cc"))
            painter.drawText(16, int(y+height/2-6), title)
            value = self.points[index][j]
            painter.setPen(QColor(color))
            painter.drawText(16, int(y+height/2+14), "—" if value is None else
                             str(round(value)) if not j else f"{value:.1f}%".replace(".", ","))
            maximum = 100 if j else max(1, max(p[0] for p in self.points))
            painter.setPen(QColor("#a8b6bc"))
            painter.drawText(142, int(y+17), "100%" if j else str(round(maximum)))
            painter.drawText(165, int(y+height-14), "0")
            painter.setPen(QColor("#465057"))
            for level in (12, (height-6)/2, height-18):
                painter.drawLine(QPointF(200,y+level), QPointF(self.width()-26,y+level))
            painter.drawLine(QPointF(x(index),y+6), QPointF(x(index),y+height-12))
            painter.setPen(QPen(QColor(color), 2))
            previous = None
            for i, point in enumerate(self.points):
                if point[j] is None:
                    previous = None
                    continue
                pos = QPointF(x(i), y+height-18-(height-30)*point[j]/maximum)
                if previous is not None:
                    painter.drawLine(previous, pos)
                if count < 45 or i == index or previous is None:
                    painter.setBrush(QColor(color))
                    size = 4 if i == index else 2
                    painter.drawEllipse(pos, size, size)
                previous = pos
        painter.setPen(QColor("#b6c4cc"))
        painter.drawText(12, self.height()-6, f"Бой {index+1} из {count}    ·    {self.dates[index]}    ·    От первого к последнему")
        painter.end()


class Profile(QWidget):
    def __init__(self, game):
        super().__init__()
        self.folder = game / "offhangar_user"
        self.settings = QSettings(str(self.folder / "lan-profile.ini"), QSettings.IniFormat)
        self.picture = self.folder / "lan-avatar.png"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.avatar = QPushButton()
        self.avatar.setFixedSize(76, 76)
        self.avatar.setStyleSheet("padding: 3px; color:#ffb767; font-weight:700")
        self.avatar.setToolTip("Выбрать локальный аватар")
        self.avatar.setAutoDefault(False)
        self.avatar.clicked.connect(self.pick)
        top.addWidget(self.avatar)
        self.name = QLineEdit(self.settings.value("name", ""))
        self.name.setPlaceholderText("Ник профиля")
        self.name.setMaxLength(24)
        self.name.setMaximumWidth(210)
        self.name.editingFinished.connect(self.save)
        self.name.returnPressed.connect(self.name.clearFocus)
        top.addWidget(self.name)
        top.addSpacing(14)
        self.info = text_label("")
        top.addWidget(self.info, 1)
        self.display()
        self.medals = text_label("", "tag")
        self.medals.setFixedHeight(24)
        layout.addWidget(self.medals)
        grid = QGridLayout()
        layout.addLayout(grid, 1)
        self.badges = []
        for i in range(6):
            frame = QFrame()
            frame.setObjectName("panel")
            stack = QVBoxLayout(frame)
            title, hint = text_label(""), text_label("", "sub")
            stack.addWidget(title)
            stack.addWidget(hint)
            self.badges.append((title, hint))
            grid.addWidget(frame, i//3, i%3)

    def display(self):
        from PySide6.QtGui import QIcon
        from PySide6.QtCore import QSize
        if self.picture.is_file():
            self.avatar.setIcon(QIcon(str(self.picture)))
            self.avatar.setIconSize(QSize(58, 58))
            self.avatar.setText("")
        else:
            self.avatar.setText(self.name.text()[:2].upper() or "+ Фото")

    def save(self):
        self.settings.setValue("name", self.name.text().strip())
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            QMessageBox.warning(self, "Профиль", "Не удалось записать профиль в папку игры.")
        self.display()

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(self, "Аватар", "", "Фото (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        if not self.set_image(path):
            QMessageBox.warning(self, "Аватар", "Не удалось прочитать изображение или сохранить его в папке игры.")

    def set_image(self, path):
        image = QPixmap(path)
        if image.isNull():
            return False
        image = image.scaled(192, 192, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        try:
            self.folder.mkdir(exist_ok=True)
        except OSError:
            return False
        if not image.copy((image.width()-192)//2, (image.height()-192)//2, 192, 192).save(str(self.picture)):
            return False
        self.display()
        return True

    def render_rows(self, rows):
        info = career(rows)
        self.info.setText(f"Любимый танк   {info['favorite']}      ·      MVP   {info['mvp']}\n"
                          f"Рекорды за бой    {info['damage']} урона   /   {info['kills']} уничтожено"
                          f"      ·      Серия побед   {info['streak']}")
        awards = achievements(rows, info)
        self.medals.setText(f"НАГРАДЫ    {sum(earned for _, _, earned in awards)} / {len(awards)}")
        for (title, hint), (name, goal, earned) in zip(self.badges, awards):
            title.setText(("★   " if earned else "☆   ") + name)
            title.setStyleSheet("font-weight:700; color:" + ("#ffb767" if earned else "#94a1a8"))
            hint.setText(goal)


class BattleDetails(QDialog):
    def __init__(self, parent, record, map_name):
        super().__init__(parent)
        self.setObjectName("root")
        self.setWindowTitle("Результаты боя")
        self.resize(min(parent.width(), 930), min(590, 188 + 33 * len(participants(record))))
        layout = QVBoxLayout(self)
        layout.addWidget(text_label(f"{record['result']}   /   {map_name}   ·   {record['date']:%d.%m.%Y %H:%M}", "title"))
        if record.get("source") == "local":
            layout.addWidget(text_label("Локальный итог при выходе в ангар. Сервер не подтвердил победителя.", "tag"))
        players = participants(record)
        if not players:
            layout.addWidget(text_label("Состав команд не записан. Доступен личный результат."))
            players = [dict(id=0, name="Вы", bot=False, team=record["team"], vehicle=record["vehicle"],
                            damage=record["damage"], kills=record["kills"], survived=record["survived"], left=False)]
        elif record.get("source") != "local":
            winners = leaders(players)
            layout.addWidget(text_label("MVP   ·   " + (", ".join(p["name"] for p in winners) or "Нет лидера по урону"), "tag"))
        table = self.table = QTableWidget(len(players), 6)
        table.setHorizontalHeaderLabels(["Команда", "Участник", "Танк", "Урон", "Уничтожено", "Итог"])
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.verticalHeader().hide()
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for i, p in enumerate(sorted(players, key=lambda x: (x["team"], -x["damage"], -x["kills"]))):
            me = not p["bot"] and p["id"] == record.get("player_id")
            state = "Вышел" if p["left"] else "—" if p.get("survived") is None else "Выжил" if p["survived"] else "Уничтожен"
            name = ("Бот  ·  " if p["bot"] else "Вы  ·  " if me else "") + p["name"]
            for j, val in enumerate((p["team"], name, p["vehicle"].split(":")[-1], p["damage"], p["kills"], state)):
                cell = QTableWidgetItem(str(val))
                cell.setTextAlignment(Qt.AlignCenter)
                cell.setForeground(QColor("#ffb767" if me else "#89d9b5" if p["team"] == record["team"] else "#ffa59b"))
                table.setItem(i, j, cell)
        layout.addWidget(table)
        layout.addWidget(text_label("MVP получает игрок с наибольшим уроном среди оставшихся до конца боя. При равенстве учитываются уничтожения.", "sub"))
