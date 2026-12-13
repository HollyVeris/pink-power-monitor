import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSettings, QThreadPool, QObject, Signal, QLockFile
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QCursor, QPainterPath
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QCheckBox, QComboBox,
    QVBoxLayout, QHBoxLayout, QSystemTrayIcon, QMenu, QProgressBar, QMessageBox,
)
from PySide6.QtSvg import QSvgRenderer
from pink_power import PROVIDERS, Reading

ROOT = Path(__file__).resolve().parent
PINK, SAGE, WARN, DIM = "#D68D96", "#A2AE78", "#EF796B", "#B6ACA5"
INK = "#432F25"


def drawing(body, size=22, view=24):
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}"
        fill="none" stroke="{INK}" stroke-width="1.45" stroke-linecap="round"
        stroke-linejoin="round">{body}</svg>"""
    pixmap = QPixmap(size * 3, size * 3)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(3)
    return pixmap


def illustration(mouse):
    field = "#F2DFD7" if mouse else "#E1E1CF"
    shape = """<path d="M58 16C35 16 31 34 34 56S24 101 60 101 83 77 86 56 85 16 62 16Z"/>
        <path d="M34 43Q36 58 45 58H75Q84 58 86 43M60 16V25M60 41V58"/>
        <rect x="56" y="25" width="8" height="16" rx="3"/>
        <path d="M57 30H63M57 33H63M57 36H63M34 50L32 62"/>""" if mouse else f"""
        <path d="M28 42Q22 32 26 15Q43 17 51 25M32 36L31 21Q39 23 44 29
        M92 42Q98 32 94 15Q77 17 69 25M88 36L89 21Q81 23 76 29"/>
        <path d="M23 56C26 12 94 12 97 56H89C85 24 35 24 31 56ZM25 56V68M95 56V68"/>
        <g transform="rotate(-22 34 78)"><rect x="21" y="59" width="26" height="38" rx="11"/>
        <path d="M32 60V96"/></g>
        <g transform="rotate(22 86 78)"><rect x="73" y="59" width="26" height="38" rx="11"/>
        <path d="M88 60V96"/></g>"""
    sprig = """<path stroke="#817E60" stroke-width=".7" d="M73 114Q102 101 110 64"/>
        <g fill="#91916F" stroke="none">
        <path d="M109 70Q102 60 111 53Q115 61 109 70M105 81Q96 75 99 64Q107 69 105 81
        M104 85Q109 73 118 74Q115 82 104 85M97 94Q89 87 93 79Q99 84 97 94
        M95 98Q105 88 113 92Q109 99 95 98M86 106Q78 99 83 92Q88 97 86 106
        M83 109Q93 102 102 107Q95 112 83 109"/></g>"""
    dots = "".join(f'<circle cx="{x}" cy="{y}" r=".8" fill="#AE907B" stroke="none"/>'
                   for x in range(10, 36, 5) for y in range(10, 36, 5) if 30 <= x+y <= 40)
    flip = "" if mouse else "translate(120 0) scale(-1 1)"
    return drawing(f"""<g transform="{flip}"><path fill="{field}" stroke="none"
        d="M7 56C19 35 26 4 58 6S105 14 111 51 107 110 68 114 0 100 7 56Z"/>
        {dots}{sprig}</g>{shape}""", 110, 120)


GEAR = """<path d="M10 2H14L15 5L17 6L20 5L22 9L19.5 11V13L22 15L20 19L17 18L15 19L14 22H10L9 19L7 18L4 19L2 15L4.5 13V11L2 9L4 5L7 6L9 5Z"/>
<circle cx="12" cy="12" r="3.5"/>"""
CLOCK = '<circle cx="12" cy="12" r="9"/><path d="M12 6V12L16 14"/>'
REFRESH = '<path d="M3 10A9 9 0 0 1 19 6L21 9M21 4V9H16M21 14A9 9 0 0 1 5 18L3 15M3 20V15H8"/>'


def icon(text, color, mouse):
    # Draw the silhouette and number separately to keep the wheel and ears clear at 16 px.
    shape = """<path d="M2 10V6C2 -1 14 -1 14 6V10Z"/>
        <path stroke="#352820" stroke-width="1" d="M8 0V7M2 6.5H14"/>
        <rect x="7" y="1.5" width="2" height="4" rx="1" fill="#352820"/>""" if mouse else f"""
        <path d="M1 7V0L6 2H10L15 0V7L13 6Q8 1 3 6Z"/>
        <path fill="#352820" d="M2 2L4 3L2 5ZM14 2L12 3L14 5Z"/>
        <path fill="none" stroke="{color}" stroke-width="1.5" d="M1 9Q1 2 8 2T15 9"/>
        <rect x="0" y="5" width="3" height="6" rx="1"/>
        <rect x="13" y="5" width="3" height="6" rx="1"/>"""
    body = f'<g stroke="none" fill="{color}">{shape}<rect y="7" width="16" height="9" rx="2"/></g>'
    image = drawing(body, 32, 16)
    image.setDevicePixelRatio(1)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(60)
    glyphs = QPainterPath()
    glyphs.addText(0, 0, font, text)
    bounds = glyphs.boundingRect()
    painter.translate(48, 69)
    painter.scale(min(84 / bounds.width(), 1.25), min(43 / bounds.height(), 1.25))
    painter.translate(-bounds.center())
    painter.fillPath(glyphs, QColor("#211914"))
    painter.end()
    result = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64):
        result.addPixmap(image.scaledToWidth(size, Qt.TransformationMode.SmoothTransformation))
    return result


class Device(QObject):
    ready = Signal(object)

    def __init__(self, name, read, color, panel, layout):
        super().__init__(panel)
        self.name, self.read, self.color = name, read, color
        self.panel = panel
        self.busy = self.low = False
        self.last = ""
        self.tray = QSystemTrayIcon(icon("…", color, color == PINK), self)
        self.tray.setToolTip(name)
        self.tray.setContextMenu(panel.menu)
        self.tray.activated.connect(self.activate)
        self.tray.show()
        self.ready.connect(self.update)
        line = QHBoxLayout()
        art = QLabel()
        art.setPixmap(illustration(color == PINK))
        line.addWidget(art)
        line.setSpacing(14)
        layout.addLayout(line)
        layout = QVBoxLayout()
        line.addLayout(layout, 1)
        layout.setSpacing(8)
        row = QHBoxLayout()
        title = QLabel(name.split(" · ")[0].removesuffix(" Champion"))
        title.setStyleSheet("font-size:15px;font-weight:600")
        row.addWidget(title)
        self.value = QLabel("…")
        row.addWidget(self.value, 0, Qt.AlignmentFlag.AlignRight)
        layout.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setValue(0)
        layout.addWidget(self.bar)
        self.note = QLabel("Проверяю связь…")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)

    def activate(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.panel.reveal()

    def poll(self):
        if not self.busy:
            self.busy = True
            QThreadPool.globalInstance().start(self.run)

    def run(self):
        try:
            result = self.read()
        except subprocess.TimeoutExpired:
            result = Reading("Истекло время ожидания")
        except Exception as exc:
            result = Reading("Ошибка опроса", detail=str(exc))
        self.ready.emit(result)

    def update(self, result):
        self.busy = False
        pct = result.percent
        online = result.connection in ("подключено", "подключена")
        valid = online and pct is not None
        color = DIM
        text = "–" if result.connection.startswith("отключ") else "?"
        if valid:
            color = WARN if pct < 20 else self.color
            text = str(pct)
        self.tray.setIcon(icon(text, color, self.color == PINK))
        self.value.setText(text + ("%" if valid else ""))
        self.value.setStyleSheet(f"font-size:24px;font-weight:700;color:{INK if valid else DIM}")
        self.bar.setValue(pct if valid else 0)
        self.bar.setStyleSheet("QProgressBar{background:#E1D6CD;border:none;border-radius:4px}"
                               "QProgressBar::chunk{border-radius:4px;background:" + color + "}")
        if pct is not None:
            if result.cached:
                self.last = f"Windows · {pct}% · давность неизвестна"
            else:
                self.last = f"USB HID · {pct}% · " + datetime.now().strftime("%d.%m %H:%M:%S")
        detail = self.last if valid else ("Последнее значение · " + self.last if self.last else "")
        message = " · ".join(filter(None, [result.connection.capitalize(), detail, result.detail]))
        source = "Windows · давность неизвестна" if result.cached else "USB HID · " + self.last.split(" · ")[-1]
        self.note.setText(result.connection.capitalize() + " · " + source if valid else message)
        self.note.setToolTip(message.replace("&", "&amp;").replace("<", "&lt;"))
        if self.panel.isVisible():
            QTimer.singleShot(0, self.panel.fit_panel)
        self.tray.setToolTip(self.name + "\n" + message)
        if valid:
            if pct < 20 and not self.low and self.panel.alerts.isChecked():
                self.tray.showMessage("Низкий заряд", self.name + f" · {pct}%")
            self.low = pct < 20


def startup(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Run",
                        0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            exe = Path(sys.executable).with_name("pythonw.exe")
            command = subprocess.list2cmdline([str(exe), str(ROOT / "tray.py"), "--quiet"])
            winreg.SetValueEx(key, "PinkPowerMonitorStandalone", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "PinkPowerMonitorStandalone")
            except FileNotFoundError:
                pass


class Panel(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Pink Power Monitor")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(436)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QWidget()
        card.setObjectName("card")
        outer.addWidget(card)
        self.setStyleSheet("""
            QWidget {color:#432F25; font:13px 'Segoe UI'; background:transparent}
            #card {background:#FCF6EF; border:1px solid #D9C9BC; border-radius:17px}
            QPushButton {border:none; padding:5px;border-radius:12px}
            QPushButton:hover, QPushButton:checked {background:#F0E3D8}
            QPushButton#refresh {background:#EAD9C9;border-radius:15px;padding:9px 18px;font-weight:600}
            QPushButton#refresh:hover {background:#E3CAB9}
            QComboBox,QAbstractItemView,QMenu,QToolTip {background:#FFF9F2;color:#432F25;padding:5px}
            QMenu::item:selected {background:#E8D9CA}
            QCheckBox::indicator {width:15px;height:15px;border:1px solid #927964;border-radius:4px}
            QCheckBox::indicator:checked {background:#A76871;border:3px double #FFF9F2}
        """)
        self.settings = QSettings(str(ROOT / "pink.ini"), QSettings.Format.IniFormat)
        self.menu = QMenu(self)
        self.menu.addAction("Открыть панель", self.reveal)
        self.menu.addAction("Обновить", self.refresh)
        self.menu.addAction("Выйти", QApplication.quit)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(19, 16, 19, 16)
        layout.setSpacing(11)
        header = QHBoxLayout()
        heading = QLabel("Pink Power")
        heading.setStyleSheet("font-size:26px;font-weight:700")
        header.addWidget(heading)
        star = QLabel()
        star.setPixmap(drawing('<path d="M12 2Q13 11 22 12Q13 13 12 22Q11 13 2 12Q11 11 12 2Z"/>'))
        header.addWidget(star)
        header.addStretch()
        gear = QPushButton()
        gear.setIcon(QIcon(drawing(GEAR)))
        gear.setIconSize(star.pixmap().deviceIndependentSize().toSize())
        gear.setToolTip("Настройки")
        gear.setCheckable(True)
        header.addWidget(gear)
        close = QPushButton()
        close.setToolTip("Свернуть в трей")
        close.setIcon(QIcon(drawing('<path d="M4 4L20 20M4 20L20 4"/>')))
        close.clicked.connect(self.hide)
        header.addWidget(close)
        layout.addLayout(header)
        self.devices = []
        for (name, read), color in zip(PROVIDERS.items(), (PINK, SAGE)):
            self.devices.append(Device(name, read, color, self, layout))
            divider = QWidget()
            divider.setFixedHeight(1)
            divider.setStyleSheet("background:#DFD1C6")
            layout.addWidget(divider)
        footer = QHBoxLayout()
        clock = QLabel()
        clock.setPixmap(drawing(CLOCK, 20))
        footer.addWidget(clock)
        self.frequency = QLabel()
        footer.addWidget(self.frequency, 1)
        button = QPushButton("  Обновить")
        button.setIcon(QIcon(drawing(REFRESH)))
        button.setObjectName("refresh")
        button.clicked.connect(self.refresh)
        footer.addWidget(button)
        layout.addLayout(footer)
        options = QWidget()
        layout.addWidget(options)
        options.hide()
        gear.toggled.connect(options.setVisible)
        gear.toggled.connect(self.fit_panel)
        layout = QVBoxLayout(options)
        row = QHBoxLayout()
        row.addWidget(QLabel("Интервал"))
        self.interval = QComboBox()
        for seconds in (15, 30, 60, 120, 300):
            self.interval.addItem(f"{seconds} с", seconds)
        self.interval.setCurrentIndex(max(0, self.interval.findData(
            self.settings.value("seconds", 60, type=int))))
        row.addWidget(self.interval)
        layout.addLayout(row)
        self.alerts = QCheckBox("Уведомлять при заряде ниже 20%")
        self.alerts.setChecked(self.settings.value("alerts", True, type=bool))
        self.alerts.toggled.connect(lambda value: self.settings.setValue("alerts", value))
        layout.addWidget(self.alerts)
        self.auto = QCheckBox("Запускать при входе в Windows")
        self.auto.setChecked(self.settings.value("startup", False, type=bool))
        self.auto.clicked.connect(self.set_startup)
        layout.addWidget(self.auto)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.interval.currentIndexChanged.connect(self.schedule)
        self.schedule()
        self.refresh()

    def set_startup(self, enabled):
        try:
            startup(enabled)
        except OSError as exc:
            self.auto.setChecked(not enabled)
            QMessageBox.warning(self, "Автозапуск", str(exc))
            return
        self.settings.setValue("startup", enabled)

    def schedule(self):
        seconds = self.interval.currentData()
        self.settings.setValue("seconds", seconds)
        self.frequency.setText({15: "Каждые 15 секунд", 30: "Каждые 30 секунд",
                                60: "Каждую минуту", 120: "Каждые 2 минуты",
                                300: "Каждые 5 минут"}[seconds])
        self.timer.start(seconds * 1000)

    def refresh(self):
        for device in self.devices:
            device.poll()

    def fit_panel(self):
        self.adjustSize()
        area = (QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
        self.move(area.right() - self.width() - 12, area.bottom() - self.height() - 12)

    def reveal(self):
        self.fit_panel()
        self.showNormal()
        self.raise_()
        self.activateWindow()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(str(ROOT / "pink.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if lock.error() == QLockFile.LockError.LockFailedError:
            (ROOT / "pink.show").touch()
        else:
            QMessageBox.warning(None, "Pink Power Monitor", "Нет доступа к папке приложения.")
        sys.exit()
    panel = Panel()
    def check_request():
        request = ROOT / "pink.show"
        if request.exists():
            request.unlink(missing_ok=True)
            panel.reveal()

    requests = QTimer()
    requests.timeout.connect(check_request)
    requests.start(750)
    if "--quiet" not in sys.argv or not QSystemTrayIcon.isSystemTrayAvailable():
        QTimer.singleShot(0, panel.reveal)
    app.exec()
