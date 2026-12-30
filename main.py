import hashlib
import json
import locale
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser

import requests
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import look
from app_paths import (
    get_app_dir,
    get_download_log_path,
    get_history_path,
    get_log_path,
)
from config_manager import ConfigManager
from download_manager import DownloadManager
from look import (
    Dropdown,
    ElidedLabel,
    Notice,
    PillBar,
    Progress,
    RoundButton,
    Sheet,
    SkyTile,
    SkyWidget,
    Switch,
    button,
    field,
    label,
    rule,
    set_kind,
    set_text,
)
from screen_recorder import ScreenRecorder
from system_audio import SYSTEM_AUDIO


def configure_text_runtime():
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


configure_text_runtime()


def write_startup_log(message):
    try:
        with open(get_log_path(), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except OSError:
        pass


write_startup_log("Module import started")

# --- Auto Update Configuration ---
CURRENT_VERSION = "2.1.0"
GITHUB_REPO_URL = "https://github.com/hairuhi/4k"
GITHUB_API_RELEASE_URL = "https://api.github.com/repos/hairuhi/4k/releases/latest"
VERSION_URL = f"{GITHUB_REPO_URL.replace('github.com', 'raw.githubusercontent.com')}/main/version.txt"
DOWNLOAD_URL = f"{GITHUB_REPO_URL}/releases/download/latest/Py4KDownloader.zip"
DOWNLOAD_SHA256_URL = f"{DOWNLOAD_URL}.sha256"

MODULES = [
    ("Video URL", "동영상 주소"),
    ("YouTube Channel", "채널 / 재생목록"),
    ("Udemy", "Udemy"),
    ("ScreenRecorder", "화면 녹화"),
]


def _parse_version(version_str):
    cleaned = str(version_str or "").strip().lstrip("vV")
    parts = re.findall(r"\d+", cleaned)
    return tuple(int(p) for p in parts) if parts else (0,)


def _is_newer_version(latest, current):
    return _parse_version(latest) > _parse_version(current)


class DownloadItem(QWidget):
    """받는 중인 영상 한 줄."""

    def __init__(self, url, title="준비 중..."):
        super().__init__()
        self.url = url
        self.save_path = ""
        self.task = None
        self.output_path = ""
        self.is_finished = False

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(7)
        top = QHBoxLayout()
        top.setSpacing(2)
        self.title_label = ElidedLabel(title)
        top.addWidget(self.title_label, 1)
        self.open_file_btn = RoundButton("file", "파일 위치", self.open_file)
        self.open_btn = RoundButton("folder", "폴더 열기", self.open_folder)
        self.cancel_btn = RoundButton("close", "취소", self.cancel_download)
        for tool in (self.open_file_btn, self.open_btn, self.cancel_btn):
            top.addWidget(tool)
        self.open_file_btn.hide()
        self.open_btn.hide()
        box.addLayout(top)

        self.progress_bar = Progress()
        box.addWidget(self.progress_bar)
        self.status_label = label("대기 중...", "dim", wrap=True)
        box.addWidget(self.status_label)
        box.addSpacing(5)
        box.addWidget(rule())

    def mouseDoubleClickEvent(self, _event):
        self.open_file_or_folder()

    def update_progress(self, d):
        if self.is_finished:
            return
        if d.get("status") == "downloading":
            pct = re.sub(r"\x1b\[[0-9;]*m", "", d.get("_percent_str", "0%")).strip()
            try:
                self.progress_bar.set_value(float(pct.replace("%", "").strip()) / 100.0)
            except ValueError:
                pass
            speed = re.sub(r"\x1b\[[0-9;]*m", "", str(d.get("_speed_str", "-"))).strip()
            eta = re.sub(r"\x1b\[[0-9;]*m", "", str(d.get("_eta_str", "-"))).strip()
            self.status_label.setText(f"{pct}  •  {speed}  •  남은 시간 {eta}")
            if self.title_label.full in ("준비 중...", "Processing...") and d.get("info_dict"):
                self.title_label.set_full(d["info_dict"].get("title", "다운로드 중..."))
        elif d.get("status") == "finished":
            self.progress_bar.set_value(1)
            self.status_label.setText("병합 / 후처리 중...")

    def set_complete(self, result):
        self.is_finished = True
        self.cancel_btn.hide()
        if result.get("cancelled"):
            self.progress_bar.set_tone("InkDim")
            self.status_label.setText("취소됨")
            return
        if result.get("success"):
            self.progress_bar.set_tone("Good")
            self.progress_bar.set_value(1)
            self.status_label.setText("완료됨")
            if result.get("info"):
                self.title_label.set_full(result["info"].get("title", "완료된 파일"))
            self.output_path = self._guess_output_path(result)
            self.open_btn.show()
            self.open_file_btn.setVisible(bool(self.output_path))
        else:
            self.progress_bar.set_tone("Coral")
            full = str(result.get("error") or "").strip() or "알 수 없는 오류"
            # 엔진이 붙인 안내문보다 실제 원인을 보여 주고, 전체 글은 마우스를 올리면 보인다
            original = re.search(r"\(Original: (.*)\)\s*$", full, re.S)
            err = (original.group(1) if original else full).strip().splitlines()[0]
            self.status_label.setText(f"오류: {re.sub(chr(27) + r'\[[0-9;]*m', '', err)}")
            self.status_label.setToolTip(full)
            self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def set_save_path(self, path):
        self.save_path = path

    def set_task(self, task):
        self.task = task

    def cancel_download(self):
        if self.task:
            self.task.cancel()
        self.cancel_btn.setEnabled(False)
        self.status_label.setText("취소 요청됨...")

    def _open_path(self, path):
        if not path or not os.path.exists(path):
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
        elif os.name == "nt":
            os.startfile(path)
        else:
            subprocess.Popen(["xdg-open", path])

    def _reveal_path(self, path):
        if not path or not os.path.exists(path):
            return self.open_folder()
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        elif os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            self._open_path(os.path.dirname(path))

    def _guess_output_path(self, result):
        info = result.get("info") or {}
        candidates = []
        for item in info.get("requested_downloads") or []:
            candidates.extend([item.get("filepath"), item.get("filename")])
        candidates.extend([info.get("filepath"), info.get("_filename"), info.get("filename")])
        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                return candidate
        return ""

    def open_file(self):
        if self.output_path and os.path.exists(self.output_path):
            self._reveal_path(self.output_path)
        else:
            self.open_folder()

    def open_file_or_folder(self):
        if self.output_path:
            self.open_file()
        else:
            self.open_folder()

    def open_folder(self):
        if self.save_path and os.path.exists(self.save_path):
            self._open_path(self.save_path)


class DownloadPage(QWidget):
    """주소를 넣고 형식을 고르는 화면. 단일 영상, 채널, Udemy 탭이 같이 쓴다."""

    def __init__(self, app, title, hint, placeholder, action, channel=False):
        super().__init__()
        self.app = app
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(16)

        # 주소와 시작 버튼
        sheet = Sheet(title)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.url = field(placeholder)
        self.url.setClearButtonEnabled(True)
        line.addWidget(self.url, 1)
        line.addWidget(button("붙여넣기", "soft", self.paste))
        sheet.box.addLayout(line)
        self.start = self.count = None
        if channel:
            line = QHBoxLayout()
            line.setSpacing(10)
            self.start, self.count = field(text="1"), field(text="10")
            for text, entry in (("시작 번호", self.start), ("가져올 개수", self.count)):
                entry.setFixedWidth(72)
                entry.setAlignment(Qt.AlignmentFlag.AlignCenter)
                entry.setAccessibleName(text)
                line.addWidget(label(text, "name"))
                line.addWidget(entry)
                line.addSpacing(12)
            line.addStretch(1)
            sheet.box.addLayout(line)
        line = QHBoxLayout()
        line.setSpacing(18)
        line.addWidget(label(hint, "dim", wrap=True), 1)
        self.go = button(action, "solid", lambda: app.start_page(self), tall=True)
        line.addWidget(self.go)
        sheet.box.addLayout(line)
        self.url.returnPressed.connect(self.go.click)
        box.addWidget(sheet)

        # 형식
        sheet = Sheet("형식")
        self.kind = PillBar([("video", "영상 (MP4)"), ("audio", "오디오 (MP3)")])
        self.resolution = Dropdown("화질", ["Best", "2160", "1440", "1080", "720", "480"], width=130)
        self.kind.changed.connect(lambda kind: self.resolution.setEnabled(kind == "video"))
        self.subtitles = Switch("자막 포함")
        sheet.add_row("종류", "", self.kind)
        sheet.add_row("화질", "Best는 가장 좋은 화질입니다", self.resolution)
        sheet.add_row("자막 포함", "한국어와 영어 자막을 같이 받습니다", self.subtitles)
        box.addWidget(sheet)

        # 로그인과 저장 위치
        sheet = Sheet("로그인과 저장")
        self.auth = PillBar([("none", "사용 안 함"), ("browser", "브라우저"), ("file", "cookies.txt")])
        sheet.add_row("쿠키", "로그인이 필요한 사이트만", self.auth)
        self.browser = Dropdown("쿠키를 가져올 브라우저", ["chrome", "edge", "firefox", "whale"])
        self.cookie_file = field("cookies.txt 파일 경로")
        self.cookie_browse = button("찾아보기", "soft", lambda: app.browse_file(self.cookie_file))
        line = QHBoxLayout()
        line.setSpacing(8)
        for part in (self.browser, self.cookie_file):
            line.addWidget(part, 1)
        line.addWidget(self.cookie_browse)
        sheet.box.addLayout(line)
        self.auth.changed.connect(self._show_auth)
        self._show_auth("none")
        self.save_path = app.add_save_path_row(sheet)
        box.addWidget(sheet)
        box.addStretch(1)

    def _show_auth(self, method):
        self.browser.setVisible(method == "browser")
        self.cookie_file.setVisible(method == "file")
        self.cookie_browse.setVisible(method == "file")

    def paste(self):
        text = QApplication.clipboard().text().strip()
        if text:
            self.url.setText(text)
        self.url.setFocus()


class App(SkyWidget):
    # 다른 스레드에서 화면을 바꿀 때는 이 신호를 거친다
    _invoke = Signal(object)

    def __init__(self):
        super().__init__()
        write_startup_log("App init started")
        self._invoke.connect(lambda call: call(), Qt.ConnectionType.QueuedConnection)

        self.config_manager = ConfigManager()
        self.config_manager.save_config()
        self.screen_recorder = ScreenRecorder()
        self.download_manager = DownloadManager(max_workers=3)

        self.setWindowTitle("Py 4K Downloader")
        self.resize(1160, 780)
        self.setMinimumSize(980, 620)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

        self.download_items = []
        self.save_path_entries = []
        self.pages = {}
        self.active_module = None
        self._update_checking = False
        self._dark = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 0, 20, 20)
        root.setSpacing(6)
        root.addLayout(self._build_header())

        self.views = QStackedWidget()
        self.views.addWidget(self._build_main_view())
        self.views.addWidget(self._scroll(self._build_settings()))
        root.addWidget(self.views, 1)

        self._rebuild_tabs()
        self.apply_sky(self.config_manager.get_sky(), fade=False)
        self._sky_timer = QTimer(self)
        self._sky_timer.timeout.connect(self._follow_time)
        self._sky_timer.start(5 * 60 * 1000)

        self.setFocus()
        self.check_for_update_async(manual=False)
        write_startup_log("App init completed")

    def ui(self, call, *args):
        """어느 스레드에서든 부를 수 있다. 화면 스레드에서 차례대로 실행된다."""
        try:
            self._invoke.emit(lambda: call(*args))
        except RuntimeError:
            pass  # 창이 이미 닫혔다

    def notify(self, title, text):
        Notice(self, title, text).exec()

    def ask(self, title, text):
        return Notice(self, title, text, yes="업데이트", no="나중에").exec() == Notice.DialogCode.Accepted

    # --- Layout ---
    def _build_header(self):
        header = QGridLayout()
        header.setContentsMargins(0, 12, 0, 6)
        header.setColumnStretch(0, 1)
        header.setColumnStretch(2, 1)
        self.gear = RoundButton("gear", "설정", self.toggle_settings, size=40, solid=True)
        header.addWidget(self.gear, 0, 0, Qt.AlignmentFlag.AlignLeft)

        self.tab_host = QHBoxLayout()
        header.addLayout(self.tab_host, 0, 1)
        self.tabs = None

        side = QHBoxLayout()
        side.setSpacing(8)
        side.addStretch(1)
        self.update_pill = button("", "solid", self._open_update)
        self.update_pill.hide()
        self._pending_update = None
        side.addWidget(self.update_pill)
        self.night_btn = RoundButton("moon", "밤하늘로 바꾸기", self.toggle_theme, size=40, solid=True)
        side.addWidget(self.night_btn)
        header.addLayout(side, 0, 2)
        return header

    def _scroll(self, content):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(content)
        return area

    def _build_main_view(self):
        view = QWidget()
        row = QHBoxLayout(view)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.page_stack = QStackedWidget()
        for key, page in (
            (
                "Video URL",
                DownloadPage(
                    self,
                    "동영상 주소",
                    "YouTube, X, Instagram, TikTok 등 여러 사이트의 주소를 알아서 알아봅니다.",
                    "동영상 주소를 붙여넣으세요",
                    "다운로드",
                ),
            ),
            (
                "YouTube Channel",
                DownloadPage(
                    self,
                    "채널 / 재생목록",
                    "목록을 불러와 고른 범위의 영상을 모두 대기열에 넣습니다.",
                    "채널 또는 재생목록 주소를 붙여넣으세요",
                    "모두 다운로드",
                    channel=True,
                ),
            ),
            (
                "Udemy",
                DownloadPage(
                    self,
                    "Udemy",
                    "수강 중인 강의는 아래에서 브라우저 쿠키나 cookies.txt를 골라 주세요.",
                    "Udemy 영상 주소를 붙여넣으세요",
                    "다운로드",
                ),
            ),
            ("ScreenRecorder", self._build_recorder_page()),
        ):
            area = self._scroll(page)
            self.pages[key] = area
            self.page_stack.addWidget(area)
        row.addWidget(self.page_stack, 13)
        row.addWidget(self._build_queue(), 8)
        return view

    def _build_queue(self):
        sheet = Sheet(
            "대기열",
            button("실패 재시도", "soft", self.retry_failed_downloads),
            button("완료 정리", "soft", self.clear_completed_items),
        )
        sheet.box.setContentsMargins(26, 20, 18, 22)
        self.empty_label = label("받는 영상이 여기에 보입니다.", "dim")
        sheet.box.addWidget(self.empty_label)
        holder = QWidget()
        self.queue_box = QVBoxLayout(holder)
        self.queue_box.setContentsMargins(0, 0, 0, 0)
        self.queue_box.setSpacing(12)
        self.queue_box.addStretch(1)
        sheet.box.addWidget(self._scroll(holder), 1)
        return sheet

    def _insert_item(self, item):
        self.queue_box.insertWidget(0, item)
        self.download_items.insert(0, item)
        self.empty_label.hide()

    def add_save_path_row(self, sheet, name="저장 위치"):
        entry = field("저장할 폴더", self.config_manager.get_default_save_path())
        entry.setAccessibleName(name)
        self.save_path_entries.append(entry)
        sheet.add_row(
            name,
            "",
            entry,
            button("찾아보기", "soft", lambda: self.browse_path(entry)),
            RoundButton("folder", "폴더 열기", lambda: self._open_existing_dir(entry.text().strip()), size=38),
            stretch=True,
        )
        return entry

    def _build_recorder_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(16)

        sheet = Sheet("화면 녹화")
        line = QHBoxLayout()
        line.setSpacing(18)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.record_status = label("대기 중", "name", wrap=True)
        words.addWidget(self.record_status)
        words.addWidget(label("전체 화면과 컴퓨터 소리를 MP4로 저장합니다.", "dim", wrap=True))
        line.addLayout(words, 1)
        self.record_btn = button("녹화 시작", "danger", self.toggle_recording, tall=True)
        line.addWidget(self.record_btn)
        sheet.box.addLayout(line)
        box.addWidget(sheet)

        sr_config = self.config_manager.get_screen_recorder_config()
        self.audio_devices = ["No audio"] + self.screen_recorder.get_audio_devices()
        if not sr_config.get("system_audio_default_v1"):
            sr_config["audio_device"] = SYSTEM_AUDIO
            sr_config["system_audio_default_v1"] = True
            self.config_manager.save_config()
        preferred = sr_config.get("audio_device")
        if preferred not in self.audio_devices:
            preferred = self._pick_default_audio_device(self.audio_devices)

        sheet = Sheet("소리와 저장")
        self.audio_menu = Dropdown("오디오 장치", self.audio_devices, preferred)
        self.audio_refresh_btn = RoundButton("refresh", "장치 새로고침", self._refresh_rec_audio_devices, size=38)
        sheet.add_row("오디오 장치", "", self.audio_menu, self.audio_refresh_btn, stretch=True)
        sheet.box.addWidget(
            label(
                "System audio는 스피커나 헤드폰으로 나오는 컴퓨터 소리를 녹음합니다. 목소리를 녹음할 때만 마이크를 고르세요.",
                "dim",
                wrap=True,
            )
        )
        self.record_path = self.add_save_path_row(sheet)
        box.addWidget(sheet)
        box.addStretch(1)
        return page

    def _build_settings(self):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        left, right = QVBoxLayout(), QVBoxLayout()
        for column, stretch in ((left, 13), (right, 8)):
            column.setSpacing(16)
            row.addLayout(column, stretch)

        sheet = Sheet("탭")
        self.module_switches = {}
        for key, text in MODULES:
            switch = Switch(f"{text} 탭 보이기", self.config_manager.get_module_status(key))
            switch.toggled.connect(lambda on, k=key: self._set_module(k, on))
            self.module_switches[key] = switch
            sheet.add_row(text, "", switch)
        left.addWidget(sheet)

        sheet = Sheet("기본 저장 폴더")
        self.default_path = field("저장할 폴더", self.config_manager.get_default_save_path())
        self.default_path.editingFinished.connect(lambda: self._set_save_path(self.default_path.text().strip()))
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.default_path, 1)
        line.addWidget(button("찾아보기", "soft", lambda: self.browse_path(self.default_path)))
        sheet.box.addLayout(line)
        left.addWidget(sheet)
        left.addStretch(1)

        sheet = Sheet("하늘")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.sky_tiles = {}
        for index, (key, text) in enumerate(look.SKIES):
            tile = SkyTile(key, text)
            tile.clicked.connect(lambda _checked=False, k=key: self.choose_sky(k))
            self.sky_tiles[key] = tile
            if index == 0:
                grid.addWidget(tile, 0, 0, 1, 2)
            else:
                grid.addWidget(tile, (index + 1) // 2, (index + 1) % 2)
        sheet.box.addLayout(grid)
        right.addWidget(sheet)

        self.update_btn = button("업데이트 확인", "solid", lambda: self.check_for_update_async(manual=True))
        sheet = Sheet("업데이트", self.update_btn)
        sheet.box.addWidget(label(f"지금 버전 {CURRENT_VERSION}", "dim"))
        right.addWidget(sheet)

        sheet = Sheet("기록", button("로그 보기", "soft", self.open_logs))
        sheet.box.addWidget(label("다운로드 로그와 기록 파일을 엽니다.", "dim", wrap=True))
        right.addWidget(sheet)
        right.addStretch(1)
        return page

    # --- Tabs ---
    def _rebuild_tabs(self):
        if self.tabs:
            self.tab_host.removeWidget(self.tabs)
            self.tabs.hide()
            self.tabs.deleteLater()
        shown = [(key, text) for key, text in MODULES if self.config_manager.get_module_status(key)]
        if not shown:
            shown = MODULES[:1]
            self.config_manager.set_module_status(shown[0][0], True)
            self.module_switches[shown[0][0]].setChecked(True)
        self.tabs = PillBar(shown, back="Bar", value=self.active_module)
        for tab in self.tabs.buttons.values():
            # 이미 고른 탭을 다시 눌러도 설정에서 돌아온다
            tab.clicked.connect(lambda _checked=False: self.select_module(self.tabs.value()))
        self.tab_host.addWidget(self.tabs)
        self.active_module = self.tabs.value()
        self.page_stack.setCurrentWidget(self.pages[self.active_module])
        if self.views.currentIndex() == 1:
            self.tabs.set_value(None)

    def select_module(self, key):
        if key not in self.pages:
            return
        self.active_module = key
        self.page_stack.setCurrentWidget(self.pages[key])
        self._show_settings(False)

    def _set_module(self, key, on):
        others = any(s.isChecked() for k, s in self.module_switches.items() if k != key)
        if not on and not others:
            self.module_switches[key].setChecked(True)
            self.notify("탭", "탭은 하나 이상 켜 두어야 합니다.")
            return
        self.config_manager.set_module_status(key, on)
        self._rebuild_tabs()

    def toggle_settings(self):
        self._show_settings(self.views.currentIndex() == 0)

    def _show_settings(self, on):
        if on:
            set_text(self.default_path, self.config_manager.get_default_save_path())
        self.views.setCurrentIndex(1 if on else 0)
        self.tabs.set_value(None if on else self.active_module)
        self.gear.set_icon("back" if on else "gear")
        self.gear.set_tip("돌아가기" if on else "설정")

    # --- Sky ---
    def apply_sky(self, sky, fade=True):
        self.set_sky(sky, fade)
        dark = look.is_dark(sky)
        if dark != self._dark:
            self._dark = dark
            look.palette.update(look.DARK if dark else look.LIGHT)
            self.setStyleSheet(look.stylesheet())
            self.night_btn.set_icon("sun" if dark else "moon")
            self.night_btn.set_tip("낮 하늘로 바꾸기" if dark else "밤하늘로 바꾸기")
        self.sky_tiles[sky].setChecked(True)
        if self.isVisible():
            look.paint_title_bar(self, self.top_color())

    def choose_sky(self, sky):
        self.config_manager.set_sky(sky)
        self.apply_sky(sky)

    def toggle_theme(self):
        self.choose_sky("day" if self._dark else "night")

    def _follow_time(self):
        if self.sky == "auto":
            self.apply_sky("auto")

    def showEvent(self, event):
        super().showEvent(event)
        look.paint_title_bar(self, self.top_color())

    def closeEvent(self, event):
        if self.screen_recorder.is_recording:
            # 녹화 파일을 끝까지 저장한 뒤에 닫는다
            self.screen_recorder.stop_recording()
            QTimer.singleShot(200, self.close)
            event.ignore()
            return
        event.accept()

    # --- Queue & Logs ---
    def clear_completed_items(self):
        kept = []
        for item in self.download_items:
            if item.is_finished:
                self.queue_box.removeWidget(item)
                item.hide()
                item.deleteLater()
            else:
                kept.append(item)
        self.download_items = kept
        self.empty_label.setVisible(not kept)

    def _open_path(self, path):
        if not path:
            return
        if os.path.isdir(path):
            target = path
        else:
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            if not os.path.exists(path):
                open(path, "a", encoding="utf-8").close()
            target = path
        if sys.platform == "darwin":
            subprocess.Popen(["open", target])
        elif os.name == "nt":
            os.startfile(target)
        else:
            subprocess.Popen(["xdg-open", target])

    def open_logs(self):
        self._open_path(get_download_log_path())
        self._open_path(get_history_path())

    def _append_download_log(self, message):
        try:
            with open(get_download_log_path(), "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
        except OSError:
            pass

    def _record_history(self, url, options, result):
        safe_options = dict(options or {})
        if safe_options.get("cookie_file"):
            safe_options["cookie_file"] = "[cookies.txt path saved locally]"
        record = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "url": url,
            "options": safe_options,
            "success": bool(result.get("success")),
            "cancelled": bool(result.get("cancelled")),
            "title": (result.get("info") or {}).get("title"),
            "error": result.get("error"),
        }
        try:
            with open(get_history_path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass
        status = "success" if record["success"] else "cancelled" if record["cancelled"] else "failed"
        self._append_download_log(f"{status}: {url} | {record.get('title') or record.get('error') or ''}")

    def retry_failed_downloads(self):
        history_path = get_history_path()
        if not os.path.exists(history_path):
            self.notify("재시도", "다운로드 기록이 아직 없습니다.")
            return
        records = []
        with open(history_path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("success") or rec.get("cancelled"):
                    continue
                records.append(rec)
        if not records:
            self.notify("재시도", "실패한 항목이 없습니다.")
            return
        latest_by_url = {}
        for rec in records:
            latest_by_url[rec.get("url")] = rec
        retry_records = list(latest_by_url.values())[-10:]
        for rec in retry_records:
            options = rec.get("options") or {}
            if options.get("cookie_file") == "[cookies.txt path saved locally]":
                options["cookie_file"] = None
            self._add_download_task(rec.get("url"), options, title="재시도: " + (rec.get("url") or ""))
        self.notify("재시도", f"실패한 {len(retry_records)}개 항목을 대기열에 다시 추가했습니다.")

    def _open_existing_dir(self, path):
        if not path:
            return
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as exc:
            self.notify("폴더 열기 실패", str(exc))
            return
        self._open_path(path)

    # --- Update Checker & Updater ---
    def check_for_update_async(self, manual=False):
        if self._update_checking:
            return
        self._update_checking = True
        if manual:
            self._set_update_button("확인 중...", False)
        threading.Thread(target=self._check_update_thread, args=(manual,), daemon=True).start()

    def _fetch_latest_release_info(self):
        # 1) Prefer version.txt on main branch
        latest_version = None
        release_url = f"{GITHUB_REPO_URL}/releases"
        zip_url = DOWNLOAD_URL
        sha_url = DOWNLOAD_SHA256_URL

        try:
            resp = requests.get(VERSION_URL, timeout=6)
            if resp.status_code == 200 and resp.text.strip():
                latest_version = resp.text.strip().splitlines()[0].strip()
        except Exception:
            pass

        # 2) Also check GitHub Releases API for downloadable ZIP asset / tag
        try:
            api_resp = requests.get(
                GITHUB_API_RELEASE_URL,
                headers={"Accept": "application/vnd.github+json"},
                timeout=6,
            )
            if api_resp.status_code == 200:
                data = api_resp.json()
                tag = (data.get("tag_name") or "").strip().lstrip("vV")
                if tag and (not latest_version or _is_newer_version(tag, latest_version)):
                    latest_version = tag
                release_url = data.get("html_url") or release_url
                for asset in data.get("assets") or []:
                    name = (asset.get("name") or "").lower()
                    if name.endswith(".zip"):
                        zip_url = asset.get("browser_download_url") or zip_url
                    elif name.endswith(".zip.sha256") or name.endswith(".sha256"):
                        sha_url = asset.get("browser_download_url") or sha_url
        except Exception:
            pass

        return latest_version, release_url, zip_url, sha_url

    def _check_update_thread(self, manual=False):
        try:
            latest_version, release_url, zip_url, sha_url = self._fetch_latest_release_info()
            if not latest_version:
                if manual:
                    self.ui(
                        lambda: self.notify(
                            "업데이트 확인",
                            "GitHub에서 최신 버전 정보를 가져올 수 없습니다.\n인터넷 연결을 확인한 뒤 다시 시도해 주세요.",
                        ),
                    )
                return

            if _is_newer_version(latest_version, CURRENT_VERSION):
                self.ui(
                    lambda: self.prompt_update(latest_version, release_url, zip_url, sha_url),
                )
            elif manual:
                self.ui(
                    lambda: self.notify(
                        "업데이트 확인",
                        f"현재 최신 버전(v{CURRENT_VERSION})을 사용 중입니다.",
                    ),
                )
        except Exception as e:
            if manual:
                self.ui(lambda err=str(e): self.notify("업데이트 확인 실패", err))
        finally:
            self._update_checking = False
            self.ui(self._set_update_button, "업데이트 확인", True)

    def _fetch_expected_sha256(self, sha_url):
        response = requests.get(sha_url, timeout=10)
        response.raise_for_status()
        raw_text = response.text.strip()
        for token in raw_text.replace("\n", " ").split():
            if len(token) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in token):
                return token.lower()
        raise ValueError("업데이트 서버의 SHA-256 형식이 올바르지 않습니다.")

    def _calculate_file_sha256(self, file_path):
        digest = hashlib.sha256()
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()

    def prompt_update(self, version, release_url, zip_url, sha_url):
        self._pending_update = (version, release_url, zip_url, sha_url)
        self.update_pill.setText(f"v{version} 업데이트")
        self.update_pill.show()
        if self.ask(
            "업데이트 가능",
            f"새 버전 (v{version})이 있습니다. (현재: v{CURRENT_VERSION})\n지금 업데이트하시겠습니까?",
        ):
            if getattr(sys, "frozen", False) and sys.platform == "win32":
                self._set_update_button("업데이트 중...", False)
                threading.Thread(
                    target=self.perform_update,
                    args=(release_url, zip_url, sha_url),
                    daemon=True,
                ).start()
            else:
                webbrowser.open(release_url)

    def perform_update(self, release_url, zip_url, sha_url):
        try:
            head = requests.head(zip_url, allow_redirects=True, timeout=10)
            if head.status_code != 200:
                self.ui(
                    lambda: (
                        self.notify(
                            "수동 업데이트",
                            "자동 설치용 ZIP 패키지가 아직 릴리즈에 등록되지 않았습니다.\nGitHub 릴리즈 페이지를 엽니다.",
                        ),
                        webbrowser.open(release_url),
                    ),
                )
                return

            target_exe = os.path.abspath(sys.executable)
            target_dir = get_app_dir()
            new_zip = os.path.join(target_dir, "Update_Py4KDownloader.zip")
            updater_bat = os.path.join(target_dir, "updater.bat")

            response = requests.get(zip_url, stream=True, timeout=30)
            response.raise_for_status()
            with open(new_zip, "wb") as f:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)

            expected_hash = self._fetch_expected_sha256(sha_url)
            actual_hash = self._calculate_file_sha256(new_zip)
            if actual_hash != expected_hash:
                try:
                    os.remove(new_zip)
                except OSError:
                    pass
                raise ValueError("업데이트 파일 해시(SHA-256)가 일치하지 않아 안전을 위해 중단했습니다.")

            batch_script = f"""
@echo off
setlocal
set "TARGET_DIR={target_dir}"
set "TARGET_EXE={target_exe}"
set "UPDATE_ZIP={new_zip}"
set "EXTRACT_DIR=%TARGET_DIR%\\_update_extract"
timeout /t 2 /nobreak >nul
if exist "%EXTRACT_DIR%" rmdir /s /q "%EXTRACT_DIR%" >nul 2>nul
powershell -NoProfile -Command "Expand-Archive -LiteralPath '%UPDATE_ZIP%' -DestinationPath '%EXTRACT_DIR%' -Force"
if errorlevel 1 goto :fail
xcopy "%EXTRACT_DIR%\\*" "%TARGET_DIR%\\" /e /i /y >nul
if errorlevel 1 goto :fail
start "" "%TARGET_EXE%"
rmdir /s /q "%EXTRACT_DIR%" >nul 2>nul
del /f /q "%UPDATE_ZIP%" >nul 2>nul
del /f /q "%~f0" >nul 2>nul
exit /b 0
:fail
del /f /q "%~f0" >nul 2>nul
exit /b 1
"""
            with open(updater_bat, "w", encoding="utf-8") as f:
                f.write(batch_script)

            subprocess.Popen(updater_bat, shell=True)
            self.ui(QApplication.quit)
        except Exception as e:
            self.ui(
                lambda err=str(e): (
                    self._set_update_button("업데이트 확인", True),
                    self.notify("업데이트 실패", err),
                ),
            )

    def _set_update_button(self, text, enabled):
        self.update_btn.setText(text)
        self.update_btn.setEnabled(enabled)
        self.update_pill.setEnabled(enabled)

    def _open_update(self):
        if self._pending_update:
            self.prompt_update(*self._pending_update)

    # --- Browse Helpers ---
    def browse_file(self, entry):
        path, _filter = QFileDialog.getOpenFileName(
            self, "cookies.txt 파일 선택", "", "Text files (*.txt);;All files (*.*)"
        )
        if path:
            set_text(entry, os.path.normpath(path))

    def browse_path(self, entry):
        initial = entry.text().strip()
        if not os.path.isdir(initial):
            initial = self.config_manager.get_default_save_path()
        path = QFileDialog.getExistingDirectory(self, "저장 폴더 선택", initial)
        if path:
            self._set_save_path(os.path.normpath(path))

    def _set_save_path(self, path):
        """기본 저장 폴더를 바꾸고 모든 화면의 저장 위치를 맞춘다."""
        if not path or path == self.config_manager.get_default_save_path():
            return
        self.config_manager.set_default_save_path(path)
        set_text(self.default_path, path)
        for entry in self.save_path_entries:
            set_text(entry, path)

    def _use_save_path(self, entry):
        """입력칸의 폴더를 만들고 기본값으로 기억한다. 만들 수 없으면 None."""
        path = entry.text().strip() or self.config_manager.get_default_save_path()
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as exc:
            self.notify("저장 경로 오류", str(exc))
            return None
        self.config_manager.set_default_save_path(path)
        return path

    # --- Screen Recorder Controls ---
    def _refresh_rec_audio_devices(self):
        devices = ["No audio"] + self.screen_recorder.get_audio_devices()
        self.audio_menu.set_values(devices)
        if self.audio_menu.value() not in devices:
            self.audio_menu.set_value(self._pick_default_audio_device(devices))

    def _pick_default_audio_device(self, devices):
        if SYSTEM_AUDIO in devices:
            return SYSTEM_AUDIO
        for device in devices:
            if "blackhole" in device.casefold():
                return device
        return devices[0] if devices else "No audio"

    def toggle_recording(self):
        if self.screen_recorder.is_recording:
            self.screen_recorder.stop_recording()
            self.record_btn.setText("저장 중...")
            self.record_btn.setEnabled(False)
            self.record_status.setText("녹화 파일 저장 중...")
            return
        save_dir = self._use_save_path(self.record_path)
        if not save_dir:
            return
        filepath = os.path.join(save_dir, f"ScreenRecord_{int(time.time())}.mp4")

        audio_device = self.audio_menu.value()
        self.config_manager.config.setdefault("screen_recorder", {})["audio_device"] = audio_device
        self.config_manager.save_config()
        if audio_device == "No audio" or not audio_device:
            audio_device = None
        else:
            match = re.match(r"\[(\d+)\]", audio_device)
            if match:
                audio_device = match.group(1)

        success = self.screen_recorder.start_recording(
            filepath, audio_device=audio_device, log_callback=self._append_download_log
        )
        if success:
            self.record_btn.setText("녹화 중지")
            set_kind(self.record_btn, "solid")
            self.record_status.setText("녹화 중... 중지를 누르면 저장됩니다.")
            self.audio_menu.setEnabled(False)
            self.audio_refresh_btn.setEnabled(False)
            QTimer.singleShot(500, self.check_recording_saved)
        else:
            self.notify("오류", "녹화를 시작할 수 없습니다.")

    def check_recording_saved(self):
        if self.screen_recorder.is_recording:
            QTimer.singleShot(1000, self.check_recording_saved)
            return
        self.record_btn.setText("녹화 시작")
        self.record_btn.setEnabled(True)
        set_kind(self.record_btn, "danger")
        self.audio_menu.setEnabled(True)
        self.audio_refresh_btn.setEnabled(True)
        if not self.screen_recorder.last_success:
            self.record_status.setText("녹화 실패")
            self.notify("녹화 실패", self.screen_recorder.last_error or "재생 가능한 녹화 파일을 저장하지 못했습니다.")
            return
        self.record_status.setText("녹화 저장 완료")

        output_path = self.screen_recorder.last_output_path
        if output_path and os.path.exists(output_path):
            title = os.path.basename(output_path)
            item = DownloadItem(output_path, title)
            self._insert_item(item)
            item.set_save_path(os.path.dirname(output_path))
            item.set_complete({"success": True, "info": {"title": title, "filepath": output_path}})
            self._append_download_log(f"recording saved: {output_path}")

    # --- Channel & Single Downloads ---
    def start_page(self, page):
        """주소 화면의 다운로드 버튼. 입력을 확인하고 대기열에 넣는다."""
        url = page.url.text().strip()
        if not url:
            self.notify("오류", "다운로드할 주소를 입력해 주세요.")
            return
        start = count = None
        if page.start:
            try:
                start, count = int(page.start.text()), int(page.count.text())
                if start < 1 or count < 1:
                    raise ValueError
            except ValueError:
                self.notify("오류", "시작 번호와 개수는 1 이상의 숫자여야 합니다.")
                return

        method = page.auth.value()
        cookie_file = page.cookie_file.text().strip() if method == "file" else None
        if method == "file" and not (cookie_file and os.path.exists(cookie_file)):
            self.notify("오류", "cookies.txt 파일을 찾을 수 없습니다.")
            return
        save_path = self._use_save_path(page.save_path)
        if not save_path:
            return

        resolution = page.resolution.value()
        options = {
            "save_path": save_path,
            "type": page.kind.value(),
            "resolution": None if resolution == "Best" else resolution,
            "subtitles": page.subtitles.isChecked(),
            "cookies_browser": page.browser.value() if method == "browser" else None,
            "cookie_file": cookie_file,
        }
        if page.start:
            threading.Thread(
                target=self._fetch_channel_thread, args=(url, start, count, options), daemon=True
            ).start()
        else:
            self._add_download_task(url, options)
            page.url.clear()

    def _fetch_channel_thread(self, url, start, count, options):
        from core import DownloaderCore

        entries = DownloaderCore().get_channel_videos(url, start=start, end=start + count - 1, options=options)
        if not entries:
            self.ui(self.notify, "안내", "가져올 영상을 찾지 못했습니다.")
            return

        for entry in entries:
            vid_url = entry.get("url") or entry.get("webpage_url")
            if not vid_url and entry.get("id"):
                vid_url = f"https://www.youtube.com/watch?v={entry.get('id')}"
            if vid_url:
                self.ui(self._add_download_task, vid_url, options, entry.get("title") or "제목 없음")

        self.ui(self.notify, "완료", f"{len(entries)}개 영상을 다운로드 대기열에 추가했습니다.")

    def _add_download_task(self, url, options, title="준비 중..."):
        item = DownloadItem(url, title)
        self._insert_item(item)
        item.set_save_path(options.get("save_path"))

        def on_complete(result):
            item.set_complete(result)
            self._record_history(url, options, result)

        item.set_task(
            self.download_manager.submit_download(
                url,
                options,
                progress_callback=lambda d: self.ui(item.update_progress, d),
                completion_callback=lambda r: self.ui(on_complete, r),
            )
        )


def create_application():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(look.FONTS)
    app.setFont(font)
    app.setWindowIcon(look.app_icon())
    return app


if __name__ == "__main__":
    try:
        if "--download-self-test" in sys.argv:
            from download_self_test import run

            sys.exit(run())
        if "--recorder-self-test" in sys.argv:
            from recorder_self_test import run

            sys.exit(run())
        if sys.platform == "win32":
            import ctypes

            # 작업 표시줄에 Python 대신 이 앱의 아이콘으로 보이게 한다
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Py4KDownloader")
        application = create_application()
        window = App()
        window.show()
        window.raise_()
        window.activateWindow()
        sys.exit(application.exec())
    except Exception:
        write_startup_log("Unhandled exception")
        with open(get_log_path(), "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
            f.write("\n")
        raise
