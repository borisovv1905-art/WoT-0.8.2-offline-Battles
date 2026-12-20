"""Local match records for one installation. Team results stay on the local computer."""
from collections import defaultdict
from datetime import datetime, timedelta
import json
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from lan_support import MODES
from career import BattleDetails, Graph, Profile, trend

TITLES = {value: key for key, value in MODES.items()}


def read_matches(game):
    records, skipped = [], 0
    folder = game / "offhangar_user/lan-stats"
    for path in folder.glob("*.json"):
        try:
            if path.stat().st_size > 65536:
                raise ValueError
            r = json.loads(path.read_bytes())
            if (not isinstance(r, dict) or not re.fullmatch("[0-9a-f]{32}", path.stem)
                    or r["match_id"] != path.stem or r["mode"] not in TITLES
                    or r["team"] not in (1, 2) or r["winner"] not in (0, 1, 2)
                    or type(r["survived"]) is not bool
                    or any(not isinstance(r[k], str) or not r[k] for k in ("map", "vehicle"))
                    or any(type(r[k]) is not int or not 0 <= r[k] <= 10**10 for k in
                           ("damage_players", "damage_bots", "kills_players", "kills_bots",
                            "shots", "hits", "finished")) or r["hits"] > r["shots"]):
                raise ValueError
            r["date"] = datetime.fromtimestamp(r["finished"])
            r["damage"] = r["damage_players"] + r["damage_bots"]
            r["kills"] = r["kills_players"] + r["kills_bots"]
            r["result"] = "Ничья" if not r["winner"] else "Победа" if r["team"] == r["winner"] else "Поражение"
            records.append(r)
        except (ValueError, KeyError, TypeError, OverflowError, OSError, RecursionError):
            skipped += 1
    return sorted(records, key=lambda r: r["finished"], reverse=True), skipped


def pct(part, total):
    return f"{100 * part / total:.1f}%".replace(".", ",") if total else "—"


def number(n):
    return f"{n:,}".replace(",", " ")


def summary(records):
    n = len(records)
    wins = sum(r["result"] == "Победа" for r in records)
    draws = sum(r["winner"] == 0 for r in records)
    damage = sum(r["damage"] for r in records)
    kills = sum(r["kills"] for r in records)
    alive = sum(r["survived"] for r in records)
    shots = sum(r["shots"] for r in records)
    hits = sum(r["hits"] for r in records)
    return (str(n), pct(wins, n), number(round(damage / n)) if n else "—",
            str(kills), pct(hits, shots), pct(alive, n)), (
            f"Победы  {wins}  ·  Поражения  {n-wins-draws}  ·  Ничьи  {draws}"
            f"     /     Урон по игрокам  {number(sum(r['damage_players'] for r in records))}"
            f"     /     По ботам  {number(sum(r['damage_bots'] for r in records))}")


class History(QDialog):
    def __init__(self, parent, game, maps):
        super().__init__(parent)
        self.game, self.maps = game, maps
        self.setObjectName("root")
        self.setWindowTitle("WoT Classic LAN   /   Личная статистика")
        self.resize(min(1020, self.screen().availableGeometry().width()-30), min(660, self.screen().availableGeometry().height()-50))
        self.setStyleSheet("""
            QDialog#root {background:#101518}
            QTableWidget {background:#151d21; alternate-background-color:#192227;
                          border:0; selection-background-color:#33434b}
            QHeaderView::section {background:#242f35; color:#b6c4cc; padding:7px; border:0}
            QTableWidget::item {padding: 0 7px;}
            QLabel#score {font:700 23px 'Segoe UI'; color:#ffb767}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(13)
        top = QHBoxLayout()
        layout.addLayout(top)
        title = QLabel("Личная статистика")
        title.setObjectName("title")
        top.addWidget(title)
        top.addStretch()
        self.period, self.mode, self.tank = QComboBox(), QComboBox(), QComboBox()
        for title, days in (("Всё время", 0), ("Сегодня", 1), ("7 дней", 7), ("30 дней", 30)):
            self.period.addItem(title, days)
        self.mode.addItem("Все режимы", None)
        for name, code in MODES.items():
            self.mode.addItem(name, code)
        for combo in (self.period, self.mode, self.tank):
            top.addWidget(combo)
            combo.currentIndexChanged.connect(self.refresh)
        update = QPushButton("Обновить")
        update.clicked.connect(self.reload)
        top.addWidget(update)
        scores = QHBoxLayout()
        layout.addLayout(scores)
        self.metrics = []
        for title in ("Бои", "Победы", "Ср. урон", "Уничтожено", "Точность", "Выживаемость"):
            card = QFrame()
            card.setObjectName("panel")
            scores.addWidget(card, 1)
            column = QVBoxLayout(card)
            heading = QLabel(title)
            heading.setObjectName("sub")
            column.addWidget(heading)
            value = QLabel()
            value.setObjectName("score")
            column.addWidget(value)
            self.metrics.append(value)
        self.details = QLabel()
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        tabs = QHBoxLayout()
        layout.addLayout(tabs)
        self.tabs = []
        for i, title in enumerate(("История боёв", "По танкам", "Прогресс", "Профиль и награды")):
            button = QPushButton(title)
            button.setCheckable(True)
            button.clicked.connect(lambda checked, index=i: self.select(index))
            self.tabs.append(button)
            tabs.addWidget(button)
        self.tabs[0].setChecked(True)
        tabs.addStretch()
        self.notice = QLabel()
        self.notice.setObjectName("sub")
        tabs.addWidget(self.notice)
        self.graph = Graph()
        self.profile = Profile(game)
        layout.addWidget(self.graph, 1)
        layout.addWidget(self.profile, 1)
        self.table = QTableWidget()
        self.table.cellDoubleClicked.connect(self.show_battle)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(35)
        layout.addWidget(self.table, 1)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty, 1)
        footer = self.footer = QLabel("Точность — доля выстрелов с подтверждённым попаданием. Наведи курсор на строку для подробностей.")
        footer.setWordWrap(True)
        footer.setObjectName("sub")
        layout.addWidget(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.reload()

    def show_battle(self, index, column=0):
        if not self.tabs[0].isChecked() or not 0 <= index < len(self.rows):
            return
        record = self.rows[index]
        dialog = BattleDetails(self, record, self.maps.get(record["map"], record["map"]))
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    def select(self, index):
        for i, tab in enumerate(self.tabs):
            tab.setChecked(i == index)
        self.refresh()

    def reload(self):
        self.records, skipped = read_matches(self.game)
        self.notice.setText(f"Пропущено файлов: {skipped}" if skipped else "История LAN-боёв")
        previous = self.tank.currentData()
        self.tank.blockSignals(True)
        self.tank.clear()
        self.tank.addItem("Все танки", None)
        for tank in sorted({r["vehicle"] for r in self.records}):
            self.tank.addItem(tank.split(":")[-1], tank)
        self.tank.setCurrentIndex(max(0, self.tank.findData(previous)))
        self.tank.blockSignals(False)
        self.refresh()

    def refresh(self):
        days = self.period.currentData()
        since = datetime.now().date() - timedelta(days=days-1) if days else None
        mode, tank = self.mode.currentData(), self.tank.currentData()
        rows = [r for r in self.records if (not since or r["date"].date() >= since)
                and (not mode or mode == r["mode"]) and (not tank or tank == r["vehicle"])]
        profile = self.tabs[3].isChecked()
        graph = self.tabs[2].isChecked()
        for combo in (self.period, self.mode, self.tank):
            combo.setVisible(not profile)
        if profile:
            rows = self.records
        self.rows = rows
        self.graph.setVisible(graph and bool(rows))
        self.profile.setVisible(profile)
        totals, detail = summary(rows)
        for label, value in zip(self.metrics, totals):
            label.setText(value)
        self.details.setText(detail)
        self.empty.setText("Нет боёв с такими фильтрами." if self.records else
                           "Здесь появится результат первого завершённого боя на новой сборке.")
        self.empty.setVisible(not rows and not profile)
        self.table.setVisible(bool(rows) and not graph and not profile)
        if profile:
            self.profile.render_rows(rows)
            self.footer.setText("За всё время. Ник и аватар хранятся на этом ПК. Нажми на фото, чтобы заменить его.")
            return
        if graph:
            self.graph.points = trend(rows)
            self.graph.dates = [r["date"].strftime("%d.%m.%Y %H:%M") for r in reversed(rows)]
            self.graph.cursor_index = None
            self.graph.update()
            self.footer.setText("Каждая точка учитывает до 10 последних боёв на тот момент. Проведи мышью по графику, чтобы увидеть значения.")
            return
        self.footer.setText("Двойной щелчок открывает подробности боя. Звёздочка означает локальный итог на момент выхода."
                            if self.tabs[0].isChecked() else "Точность учитывает выстрелы с подтверждённым попаданием.")
        if self.tabs[1].isChecked():
            headers = ["Танк", "Бои", "Победы", "Ср. урон", "Уничтожено", "Точность", "Выживаемость"]
            groups = defaultdict(list)
            for r in rows:
                groups[r["vehicle"]].append(r)
            content = [([name.split(":")[-1], *summary(group)[0]], summary(group)[1])
                       for name, group in sorted(groups.items(), key=lambda g: -len(g[1]))]
        else:
            headers = ["Дата", "Исход", "Танк", "Карта", "Режим", "Урон", "Уничт.", "Попадания"]
            content = []
            for r in rows:
                tip = (f"Урон по игрокам / ботам   {r['damage_players']} / {r['damage_bots']}"
                       f"   ·   Уничтожено   {r['kills_players']} / {r['kills_bots']}"
                       + ("   ·   Выжил" if r["survived"] else "   ·   Уничтожен"))
                outcome = r["result"]
                if r.get("source") == "local":
                    outcome += " *"
                    tip = "Локальный итог на момент выхода. Сервер не подтвердил исход.   ·   " + tip
                content.append(([r["date"].strftime("%d.%m.%y %H:%M"), outcome, r["vehicle"].split(":")[-1],
                                 self.maps.get(r["map"], r["map"]), TITLES[r["mode"]], number(r["damage"]),
                                 str(r["kills"]), f"{r['hits']} / {r['shots']}"], tip))
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(content))
        for i, (values, tip) in enumerate(content):
            for j, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(tip)
                if value in ("Победа", "Поражение"):
                    cell.setForeground(QColor("#89d9b5" if value == "Победа" else "#ff9789"))
                cell.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(i, j, cell)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        if self.tabs[1].isChecked():
            header.setSectionResizeMode(QHeaderView.Stretch)
        else:
            header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setMinimumSectionSize(80)
        self.table.scrollToTop()
