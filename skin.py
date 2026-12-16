from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from charts import INK, MUTED, font

PATHS = {
    "open": "M3 7V5Q3 4 5 4H10L13 7H20Q21 7 21 9 M2 10H22L20 20H4Z",
    "plus": "M5 12H19M12 5V19",
    "settings": "M3 6H9M13 6H21M3 18H13M17 18H21M3 12H4M8 12H21 M13 6a2 2 0 1 0-4 0a2 2 0 1 0 4 0M8 12a2 2 0 1 0-4 0a2 2 0 1 0 4 0M17 18a2 2 0 1 0-4 0a2 2 0 1 0 4 0",
    "down": "M12 3V15M7 10L12 15L17 10M4 15V20H20V15",
    "wave": "M2 12H6L9 4L14 20L17 12H22",
    "fft": "M3 20V16M7 20V4M11 20V13M15 20V8M19 20V17M22 20V19",
    "cross": "M3 12H21M12 3V21M19 12a7 7 0 1 1-14 0a7 7 0 1 1 14 0",
    "reset": "M5 9A8 8 0 1 1 5 16M5 4V9H10",
    "expand": "M3 9V3H9M15 3H21V9M21 15V21H15M3 15V21H9",
    "files": "M6 3H19V17H6ZM3 7V21H15M10 8H15M10 12H15",
    "more": "M4 12h.4M12 12h.4M20 12h.4",
    "swap": "M3 8H21L17 4M21 16H3L7 20",
    "bolt": "M13 2L4 14H11L10 22L20 9H13Z",
    "help": "M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M9 9A3 3 0 1 1 13 12Q12 12 12 14M12 17h.2",
    "spark": "M10 4L12.2 10L18 12L12.2 14L10 20L8 14L2 12L8 10Z M19 2V8M16 5H22M19 17V21M17 19H21",
    "close": "M6 6L18 18M6 18L18 6",
    "arrow": "M6 9L12 15L18 9",
    "play": "M7 4L19 12L7 20Z",
    "ruler": "M3 8H21V17H3ZM7 8V12M11 8V10M15 8V12M18 8V10",
    "save": "M4 4H16L20 8V20H4ZM8 4V10H15V4M8 20V14H16V20",
}


def icon(key, color=INK):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path stroke="{color}" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="{PATHS[key]}"/></svg>'
    pic = QPixmap(48, 48)
    pic.fill(Qt.transparent)
    p = QPainter(pic)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    return QIcon(pic)


def logo():
    pic = QPixmap(256, 256)
    pic.fill(Qt.transparent)
    p = QPainter(pic)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect x="0" y="0" width="48" height="48" rx="13" fill="#45e4bd"/><path stroke="#09222b" fill="none" stroke-width="4" stroke-linejoin="round" stroke-linecap="round" d="M7 25H14L19 12L27 36L33 21L36 25H41"/></svg>'
    QSvgRenderer(svg).render(p)
    p.end()
    return pic


def txt(s, color=INK, px=13, bold=False, face=None):
    a = QLabel(s)
    a.setTextFormat(Qt.PlainText)
    a.setStyleSheet("color:" + color + ";background:transparent;")
    a.setFont(font(px, 600 if bold else 400, face or "Microsoft YaHei UI"))
    return a


def btn(s, fn=None, key=None, kind="", tip=""):
    b = QPushButton(s)
    b.setProperty("role", kind)
    if key:
        b.setIcon(icon(key, "#09242a" if kind == "primary" else INK))
    b.setIconSize(QSize(17, 17))
    if fn:
        b.clicked.connect(lambda: fn())
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if not s:
        b.setFixedSize(32, 32)
    return b


def frame(style="panel", h=False, pad=12, gap=8):
    a = QFrame() if style else QWidget()
    if style:
        a.setObjectName(style)
    layout = (QHBoxLayout if h else QVBoxLayout)(a)
    layout.setContentsMargins(*((pad,) * 4 if isinstance(pad, int) else pad))
    layout.setSpacing(gap)
    return a, layout


def row(parent_layout, *items, gap=8):
    layout = QHBoxLayout()
    layout.setSpacing(gap)
    for w in items:
        if type(w) is int:
            layout.addStretch(w)
        else:
            layout.addWidget(w)
    parent_layout.addLayout(layout)
    return layout


class Choice(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.drawPixmap(
            self.width() - 22,
            (self.height() - 14) // 2,
            icon("arrow", MUTED).pixmap(14, 14),
        )
        p.end()


def combo(items):
    b = Choice()
    b.addItems(list(items))
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    b.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    b.setMinimumContentsLength(2)
    return b


def hr():
    w = QFrame()
    w.setFixedHeight(1)
    w.setStyleSheet("background:#263345")
    return w


SHEET = """
QMainWindow,QDialog,QWidget#base{background:#0a111c;}
QWidget{color:#dbe7f4;}
QWidget:disabled{color:#657689;}
QFrame#panel{background:#101925;border:1px solid #243144;border-radius:11px;}
QFrame#bar{background:#101925;border-bottom:1px solid #223044;}
QFrame#rail{background:#101925;border-right:1px solid #223044;}
QFrame#metric{background:#152232;border:1px solid #253347;border-radius:8px;}
QFrame#notice{background:#112c30;border:1px solid #1f4547;border-radius:8px;}
QPushButton,QToolButton,QLineEdit,QComboBox,QSpinBox{border-radius:6px;background:#172435;border:1px solid #304055;min-height:30px;padding:0 10px;}
QPushButton:hover,QComboBox:hover,QLineEdit:focus{background:#20334a;border-color:#58748c;}
QPushButton:pressed{background:#132a38;}
QPushButton:checked{background:#153738;color:#63efd0;border-color:#236659;}
QPushButton[role=primary]{background:#48e0bd;color:#09252a;border:1px solid #48e0bd;font-weight:600;}
QPushButton[role=primary]:hover{background:#7df1d6;}
QPushButton[role=flat]{background:transparent;border:0;padding:0 5px;}
QPushButton[role=flat]:hover{background:#213043;}
QPushButton[role=flat]:checked{background:#254351;}
QPushButton:disabled{background:#14202e;color:#60748a;border-color:#223244;}
QPushButton::menu-indicator{width:0;}
QComboBox{padding-right:4px;}
QComboBox::drop-down{border:0;width:21px;}
QComboBox::down-arrow{image:none;}
QMenu,QAbstractItemView,QTextBrowser,QPlainTextEdit,QTextEdit,QTableWidget,QListWidget{background:#132030;border:1px solid #304155;selection-background-color:#23584e;selection-color:white;outline:none;}
QMenu{padding:6px;}
QMenu::item{padding:7px 22px;border-radius:4px;}
QMenu::item:selected{background:#254056;}
QMenu::separator{height:1px;background:#304155;margin:5px;}
QToolTip{background:#203348;color:white;border:1px solid #3b5069;padding:5px;}
QHeaderView::section,QTableCornerButton::section{background:#1a293a;color:#aec0d3;padding:6px;border:0;}
QTableWidget{gridline-color:#25354a;}
QCheckBox{spacing:7px;}
QScrollArea{background:transparent;border:0;}
QScrollBar:vertical{background:#101925;width:7px;}
QScrollBar::handle:vertical{background:#40536a;min-height:30px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QSplitter::handle{background:transparent;}
QSplitter::handle:hover{background:#263747;}
QMessageBox{background:#122030;}
"""
