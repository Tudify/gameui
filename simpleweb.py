import sys, os
from PyQt6.QtWidgets import QApplication, QMainWindow, QListWidget, QLineEdit, QPushButton, QVBoxLayout, QLabel, QWidget
from PyQt6.QtCore import QUrl, Qt, QEvent, QTimer, QProcess
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import (QWebEngineSettings, QWebEngineProfile, QWebEnginePage,)
from PyQt6.QtNetwork import QNetworkInformation
from PyQt6.QtGui import QGuiApplication
import urllib.parse
import subprocess

UserAgent = (f"Mozilla/5.0 (Linux/tudifyGameCenter 0.1) AppleWebKit/605.1.15 (KHTML, like Gecko) SWE-Kiosk/4.1.0 Safari/605.1.15")

def _kiosk_fixed_url() -> str:
    url = os.getenv("SIMPLEWEB_FIXED_URL") or os.getenv("SIMPLEWEB_KIOSK_URL") or "https://tudify.co.uk/gameUI/home.htm"
    url = (url or "").strip()
    if not url:
        url = "https://tudify.co.uk/gameUI/home.htm"
    if "://" not in url:
        url = "https://" + url
    return url


KIOSK_FIXED_URL = _kiosk_fixed_url()
KIOSK_FIXED_QURL = QUrl(KIOSK_FIXED_URL)
KIOSK_FIXED_HOST = (KIOSK_FIXED_QURL.host() or "").lower()


class KioskPage(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, parent=None):
        super().__init__(profile, parent)

    def _is_allowed_mainframe_url(self, url: QUrl) -> bool:
        if not url.isValid():
            return False
        if url.isRelative():
            return True
        scheme = (url.scheme() or "").lower()
        if scheme in ("about", "data", "blob"):
            return True
        if scheme == "simpleweb":
            return True
        if scheme not in ("http", "https"):
            return False
        host = (url.host() or "").lower()
        if not KIOSK_FIXED_HOST:
            return False
        return host == KIOSK_FIXED_HOST or host.endswith("." + KIOSK_FIXED_HOST)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame:
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        if (url.scheme() or "").lower() == "simpleweb":
            self._handle_simpleweb_url(url)
            return False

        if self._is_allowed_mainframe_url(url):
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        view = self.parent()
        if isinstance(view, QWebEngineView):
            QTimer.singleShot(0, lambda: view.setUrl(KIOSK_FIXED_QURL))
        return False

    def _handle_simpleweb_url(self, url: QUrl) -> None:
        action = (url.host() or "").strip().lower()
        if action != "launch":
            return

        query = urllib.parse.parse_qs(url.query() or "", keep_blank_values=True)
        item_id = (query.get("id", [""])[0] or "").strip().lower()

        if sys.platform != "darwin":
            return

        app_map = {
            "messages": ("open", ["-a", "Messages"]),
            "imessage": ("open", ["-a", "Messages"]),
            "chess": ("open", ["-a", "Chess"]),
            "steam": ("open", ["-a", "Steam"]),
            "shutdown": ("shutdown", ["-h", "now"]),
            "restart": ("shutdown", ["-r", "now"]),
        }
        program_args = app_map.get(item_id)
        if not program_args:
            return

        program, args = program_args
        QProcess.startDetached(program, args)


class NetworkDialog(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Network")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setWindowState(Qt.WindowState.WindowFullScreen)

        self.layout = QVBoxLayout()
        self.network_list = QListWidget()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.clicked.connect(self.connect_network)

        self.layout.addWidget(QLabel("Available Networks:"))
        self.layout.addWidget(self.network_list)
        self.layout.addWidget(QLabel("Password:"))
        self.layout.addWidget(self.password_edit)
        self.layout.addWidget(self.connect_btn)

        central = QWidget()
        central.setLayout(self.layout)
        self.setCentralWidget(central)

        self.scan_networks()

    def scan_networks(self):
        try:
            result = subprocess.run(['/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport', '-s'], capture_output=True, text=True, timeout=10)
            lines = result.stdout.strip().split('\n')
            if lines:
                lines = lines[1:]  # Skip header
            for line in lines:
                parts = line.split()
                if parts:
                    ssid = parts[0]
                    self.network_list.addItem(ssid)
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass

    def connect_network(self):
        selected = self.network_list.currentItem()
        if not selected:
            return
        ssid = selected.text()
        password = self.password_edit.text()
        try:
            subprocess.run(['networksetup', '-setairportnetwork', 'en0', ssid, password], check=True, timeout=30)
            self.hide()
            self.parent().show()
        except subprocess.CalledProcessError:
            # Could show error message, but basic
            pass
        except subprocess.TimeoutExpired:
            pass

    def keyPressEvent(self, event):
        # Prevent escape etc.
        pass


class KioskWebView(QWebEngineView):
    def __init__(self, fixed_url: QUrl, parent=None):
        super().__init__(parent)
        self._fixed_url = fixed_url

    def createWindow(self, window_type):
        return self


class KioskWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SimpleWeb Kiosk")

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setWindowState(Qt.WindowState.WindowFullScreen)

        self.browser = KioskWebView(KIOSK_FIXED_QURL, self)
        self.browser.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setCentralWidget(self.browser)

        profile = QWebEngineProfile.defaultProfile()
        profile.setHttpUserAgent(UserAgent)
        profile.downloadRequested.connect(lambda dl: dl.cancel())

        page = KioskPage(profile, self.browser)
        page.permissionRequested.connect(lambda p: p.deny())
        page.fileSystemAccessRequested.connect(lambda r: r.deny())
        self.browser.setPage(page)

        settings = self.browser.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)

        self.browser.setUrl(KIOSK_FIXED_QURL)

        # Network monitoring
        self.network_info = QNetworkInformation.instance()
        if self.network_info:
            self.network_info.reachabilityChanged.connect(self.on_reachability_changed)

        # Display monitoring
        app = QGuiApplication.instance()
        app.screenAdded.connect(self.on_screen_changed)
        app.screenRemoved.connect(self.on_screen_changed)

        self.network_dialog = None

    def on_reachability_changed(self, reachability):
        if reachability == QNetworkInformation.Reachability.NotReachable:
            self.hide()
            self.show_network_dialog()
        else:
            if self.network_dialog and self.network_dialog.isVisible():
                self.network_dialog.hide()
            self.show()

    def on_screen_changed(self, screen):
        self.showFullScreen()

    def show_network_dialog(self):
        if not self.network_dialog:
            self.network_dialog = NetworkDialog(self)
        self.network_dialog.showFullScreen()

    def closeEvent(self, event):
        event.ignore()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            if not (self.windowState() & Qt.WindowState.WindowFullScreen):
                QTimer.singleShot(0, self.showFullScreen)
        super().changeEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_F11):
            return

        if (event.modifiers() & Qt.KeyboardModifier.AltModifier) and key == Qt.Key.Key_F4:
            return

        if (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and key in (
            Qt.Key.Key_W,
            Qt.Key.Key_T,
            Qt.Key.Key_L,
            Qt.Key.Key_U,
            Qt.Key.Key_Q,
            Qt.Key.Key_Comma,
        ):
            return

        super().keyPressEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("SimpleWeb")
    app.setApplicationDisplayName("SimpleWeb")
    app.setOrganizationName("Tudify")
    window = KioskWindow()
    window.showFullScreen()
    sys.exit(app.exec())
