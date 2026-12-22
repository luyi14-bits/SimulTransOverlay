"""Qt subtitles. Only signals cross the boundary between audio workers and Qt."""
import ctypes
import logging
import sys
import threading
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QPoint, Qt, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

logger = logging.getLogger(__name__)

THEMES = {
    "dark":   {"bg": "#090D13", "fg": "#FFFFFF", "opacity": 0.5},
    "light":  {"bg": "#FFFFFF", "fg": "#131923", "opacity": 0.8},
    "glass":  {"bg": "#2B3948", "fg": "#FFFFFF", "opacity": 0.4},
    "blue":   {"bg": "#1a1a2e", "fg": "#00d2ff", "opacity": 0.5},
    "green":  {"bg": "#0a1a0a", "fg": "#00ff88", "opacity": 0.5},
    "purple": {"bg": "#1a0a2e", "fg": "#c084fc", "opacity": 0.5},
    "red":    {"bg": "#2e0a0a", "fg": "#ff8585", "opacity": 0.5},
    "orange": {"bg": "#2e1a0a", "fg": "#ffad56", "opacity": 0.5},
    "pink":   {"bg": "#2e0a1a", "fg": "#ff92c8", "opacity": 0.5},
    "cyber":  {"bg": "#000000", "fg": "#00ff00", "opacity": 0.4},
    "sunset": {"bg": "#1a0a00", "fg": "#ffaa66", "opacity": 0.5},
    "ocean":  {"bg": "#001a2e", "fg": "#66ddff", "opacity": 0.5},
}

_TOOL_FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
               | Qt.WindowType.Tool)


def _icon():
    """An embedded caption mark, including in the frozen executable."""
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#102D31"))
        p.drawRoundedRect(1, 1, 46, 46, 12, 12)
        pen = QPen(QColor("#82ECD1"), 5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        for x, y, w in ((11, 18, 26), (11, 30, 12), (31, 30, 6)):
            p.drawLine(x, y, x + w, y)
    return QIcon(pixmap)


class TranslucentWidget(QWidget):
    """Only the background is translucent. Keep text at full contrast."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bg_color = QColor(0, 0, 0, 128)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_bg_color(self, color):
        self._bg_color = QColor(color)
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(self._bg_color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(self.rect(), 10, 10)


class _Toolbar(TranslucentWidget):
    """Separate, interactive handle above the click-through subtitle surface."""

    def __init__(self, overlay):
        super().__init__(overlay)
        self.setWindowFlags(_TOOL_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.set_bg_color(QColor(16, 33, 38, 235))
        # Qt already owns the toolbar. A Python back-reference would let cyclic
        # GC destroy both windows on whichever inference thread triggered it.
        self._drag = None
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        box = QHBoxLayout(self)
        box.setContentsMargins(7, 3, 4, 3)
        box.setSpacing(1)
        grip = QLabel("⠿")
        grip.setToolTip("拖动字幕")
        grip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        grip.setStyleSheet("color: #96c5c3; font-size: 16px; padding: 0 4px;")
        box.addWidget(grip)
        self.settings_button = QPushButton("设置")
        self.quit_button = QPushButton("×")
        self.quit_button.setObjectName("quit")
        for button, name, width in ((self.settings_button, "字幕设置", 46),
                                    (self.quit_button, "退出同传", 27)):
            button.setFixedSize(width, 25)
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            box.addWidget(button)
        self.setStyleSheet("""
            QPushButton { color: #ecf7f7; border: none; border-radius: 6px; font-size: 13px; }
            QPushButton:hover, QPushButton:focus { background: #245952; }
            QPushButton#quit { font-size: 18px; }
            QPushButton#quit:hover { background: #b83244; }
        """)
        self.settings_button.clicked.connect(overlay.settings_requested.emit)
        self.quit_button.clicked.connect(overlay.close)
        self.setFixedSize(self.sizeHint())

    def reposition(self):
        overlay = self.parentWidget()
        self.move(overlay.x() + overlay.width() - self.width(),
                  overlay.y() - self.height() - 4)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.parentWidget().pos()

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            pos = event.globalPosition().toPoint()
            self.parentWidget().place(pos - self._drag, QApplication.screenAt(pos))

    def mouseReleaseEvent(self, event):
        self._drag = None


def _label():
    label = QLabel()
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class SubtitleOverlay(QMainWindow):
    settings_requested = Signal()
    closed = Signal()
    _subtitle = Signal(str)
    _status = Signal(str)

    def __init__(self, settings=None):
        super().__init__()
        self.always_on_top = self.click_through = True
        self.setWindowTitle("SimulTransOverlay")
        self.setWindowFlags(_TOOL_FLAGS | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.history = []
        self.theme = "dark"
        self.font_size, self.history_lines, self.opacity = 24, 2, 0.5
        self.window_width, self.window_height = 600, 100
        central = TranslucentWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(4)
        self.history_layout = QVBoxLayout()
        self.history_layout.setSpacing(2)
        layout.addLayout(self.history_layout)
        self.current_label = _label()
        self.current_label.hide()
        self.status_label = _label()
        self.status_label.setText("正在初始化…")
        layout.addWidget(self.current_label)
        layout.addWidget(self.status_label)
        self.toolbar = _Toolbar(self)
        self._subtitle.connect(self._render_subtitle)
        self._status.connect(self._render_status)
        self.apply_settings(settings or {})
        screen = self.screen().availableGeometry()
        self.place(QPoint(screen.center().x() - self.width() // 2,
                          screen.bottom() - self.height() - screen.height() // 11))

    @property
    def is_visible(self):
        return self.isVisible()

    def apply_settings(self, settings):
        self.font_size = max(12, min(72, int(settings.get("font_size", self.font_size))))
        self.history_lines = max(0, min(5, int(settings.get("history_lines", self.history_lines))))
        self.window_width = max(240, int(settings.get("window_width", self.window_width)))
        self.window_height = max(50, int(settings.get("window_height", self.window_height)))
        self.history = self.history[-self.history_lines:] if self.history_lines else []
        self.set_theme(settings.get("theme", self.theme))
        self.set_opacity_value(float(settings.get("background_opacity", self.opacity)))

    def set_theme(self, name):
        self.theme = name if name in THEMES else "dark"
        theme = THEMES[self.theme]
        self.set_opacity_value(theme["opacity"])
        self.current_label.setStyleSheet(
            f"color: {theme['fg']}; font-size: {self.font_size}px; font-weight: 600;"
        )
        self.status_label.setStyleSheet(f"color: {theme['fg']}; font-size: 16px;")
        self._update_history()

    def set_opacity_value(self, value):
        self.opacity = max(0.1, min(1.0, value))
        bg = QColor(THEMES[self.theme]["bg"])
        bg.setAlphaF(self.opacity)
        self.centralWidget().set_bg_color(bg)

    def show_text(self, text):
        """Safe to call from a worker, even one without its own Qt event loop."""
        if text and text.strip():
            self._subtitle.emit(text)

    def show_status(self, text):
        self._status.emit(text)

    @Slot(str)
    def _render_subtitle(self, text):
        current = self.current_label.text()
        if current and self.history_lines:
            self.history.append(current)
            self.history = self.history[-self.history_lines:]
        self.status_label.hide()
        self.current_label.setText(text)
        self.current_label.show()
        self._update_history()

    @Slot(str)
    def _render_status(self, text):
        self.status_label.setText(text)
        self.status_label.setVisible(bool(text))
        self.current_label.setVisible(not text and bool(self.current_label.text()))
        self._update_history()

    def _update_history(self):
        while self.history_layout.count():
            label = self.history_layout.takeAt(0).widget()
            label.hide()
            label.deleteLater()
        if self.status_label.isHidden():
            for text in self.history:
                label = _label()
                label.setText(text)
                label.setStyleSheet(
                    f"font-size: {max(12, self.font_size - 5)}px; color: {THEMES[self.theme]['fg']};"
                )
                self.history_layout.addWidget(label)
                # Qt normally shows newly inserted widgets on the next event.
                # Include them in height-for-width measurement in this update.
                label.ensurePolished()
                label.show()
        screen = self.screen().availableGeometry()
        width = min(self.window_width, screen.width())
        layout = self.centralWidget().layout()
        self.current_label.ensurePolished()
        self.status_label.ensurePolished()
        layout.invalidate()
        layout.activate()
        height = max(self.window_height, layout.heightForWidth(width))
        old_bottom = self.y() + self.height()
        self.resize(width, min(height, screen.height() - self.toolbar.height() - 4))
        self.place(QPoint(self.x(), old_bottom - self.height()))

    def place(self, pos, screen=None):
        bounds = (screen or self.screen()).availableGeometry()
        x = max(bounds.left(), min(pos.x(), bounds.right() - self.width() + 1))
        y = max(bounds.top() + self.toolbar.height() + 4,
                min(pos.y(), bounds.bottom() - self.height() + 1))
        self.move(x, y)
        self.toolbar.reposition()

    def moveEvent(self, event):
        super().moveEvent(event)
        self.toolbar.reposition()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.toolbar.reposition()

    def showEvent(self, event):
        super().showEvent(event)
        self.toolbar.reposition()
        self.toolbar.show()

    def hideEvent(self, event):
        self.toolbar.hide()
        super().hideEvent(event)

    def closeEvent(self, event):
        self.toolbar.hide()
        super().closeEvent(event)
        self.closed.emit()

    @Slot()
    def toggle_visibility(self):
        self.setVisible(not self.isVisible())


class _Hotkeys(QAbstractNativeEventFilter):
    """Only two named Windows shortcuts, no keyboard hook or polling."""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.registered = {}
        for key, callback in (("T", owner.overlay.toggle_visibility), ("Q", owner.quit)):
            ident = 0x5300 + ord(key)
            # MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, registered to the Qt thread.
            if self.user32.RegisterHotKey(None, ident, 0x4006, ord(key)):
                self.registered[ident] = callback
            else:
                logger.warning("Shortcut Ctrl+Shift+%s unavailable (%d)", key, ctypes.get_last_error())

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_dispatcher_MSG" and message:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam in self.registered:
                self.registered[msg.wParam]()
                return True, 0
        return False, 0

    def release(self):
        for ident in self.registered:
            self.user32.UnregisterHotKey(None, ident)
        self.registered.clear()


class OverlayApp(QObject):
    _quit = Signal()

    def __init__(self, config=None, config_path=None):
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("Create OverlayApp on the main thread")
        app = QApplication.instance() or QApplication([])
        super().__init__()
        self.app = app
        self._old_quit = app.quitOnLastWindowClosed()
        app.setQuitOnLastWindowClosed(False)
        if config is None:
            from .config_loader import load_config
            config = load_config(config_path)
        self.config = config
        self.config_path = config_path
        self.overlay = SubtitleOverlay(self.config.get("overlay", {}))
        self.overlay.setWindowIcon(_icon())
        self.panel = self.tray = self.hotkeys = None
        self._closed = False
        self.overlay.settings_requested.connect(self._open_settings)
        self.overlay.closed.connect(self.quit)
        self._quit.connect(self.app.quit)
        self.app.aboutToQuit.connect(self.close)
        if sys.platform == "win32" and app.platformName() == "windows":
            self.hotkeys = _Hotkeys(self)
            app.installNativeEventFilter(self.hotkeys)
            if QSystemTrayIcon.isSystemTrayAvailable():
                self._setup_tray()

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self.overlay.windowIcon(), self)
        self.tray.setToolTip("SimulTransOverlay")
        self.menu = QMenu()
        self.menu.addAction("显示或隐藏字幕", self.overlay.toggle_visibility)
        self.menu.addAction("设置", self._open_settings)
        self.menu.addSeparator()
        self.menu.addAction("退出", self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.show()

    @Slot()
    def _open_settings(self):
        if self.panel is None:
            from .control_panel import ControlPanel
            self.panel = ControlPanel(self.config, self.overlay, config_path=self.config_path)
            self.panel.config_saved.connect(self._apply_settings)
            self.panel.finished.connect(self._panel_closed)
        self.panel.showNormal()
        self.panel.raise_()
        self.panel.activateWindow()

    @Slot(int)
    def _panel_closed(self, result):
        if self.panel is not None:
            self.panel.deleteLater()
            self.panel = None

    @Slot(dict)
    def _apply_settings(self, config):
        self.config = config
        self.overlay.apply_settings(config["overlay"])

    def show_status(self, text):
        self.overlay.show_status(text)

    def show(self):
        self.overlay.show()
        try:
            return self.app.exec()
        finally:
            self.close()

    def quit(self):
        self._quit.emit()

    @Slot()
    def close(self):
        if self._closed:
            return
        self._closed = True
        if self.hotkeys:
            self.app.removeNativeEventFilter(self.hotkeys)
            self.hotkeys.release()
            self.hotkeys = None
        if self.panel is not None:
            self.panel.reject()
        if self.tray:
            self.tray.hide()
        self.overlay.hide()
        self.app.setQuitOnLastWindowClosed(self._old_quit)
