import ctypes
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
import tkinter.font as tkfont
from tkinter import filedialog, messagebox

import requests

from app_paths import (
    get_app_dir,
    get_default_download_dir,
    get_download_log_path,
    get_history_path,
    get_log_path,
)
from config_manager import ConfigManager
from download_manager import DownloadManager
from screen_recorder import ScreenRecorder
from system_audio import SYSTEM_AUDIO

UI_FONT_FAMILY = None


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


def fallback_ui_font_family():
    if sys.platform.startswith("win"):
        return "Malgun Gothic"
    if sys.platform == "darwin":
        return "SF Pro Display"
    return "DejaVu Sans"


def ui_font(size, weight=None):
    family = UI_FONT_FAMILY or fallback_ui_font_family()
    if weight:
        return (family, size, weight)
    return (family, size)


def configure_ui_fonts(root):
    global UI_FONT_FAMILY

    candidates = {
        "win32": ("Malgun Gothic", "Segoe UI", "Arial", "Tahoma"),
        "darwin": ("Apple SD Gothic Neo", "SF Pro Display", "Helvetica Neue", "Arial"),
        "linux": ("Noto Sans CJK KR", "DejaVu Sans", "Arial"),
    }
    platform_key = "win32" if sys.platform.startswith("win") else sys.platform
    preferred = candidates.get(platform_key, candidates["linux"])

    try:
        available = {font_name.casefold(): font_name for font_name in tkfont.families(root)}
    except Exception:
        available = {}

    UI_FONT_FAMILY = next(
        (available[name.casefold()] for name in preferred if name.casefold() in available),
        fallback_ui_font_family(),
    )

    if ctk.ThemeManager.theme.get("CTkFont"):
        ctk.ThemeManager.theme["CTkFont"]["family"] = UI_FONT_FAMILY

    named_fonts = (
        "TkDefaultFont",
        "TkTextFont",
        "TkFixedFont",
        "TkMenuFont",
        "TkHeadingFont",
        "TkCaptionFont",
        "TkSmallCaptionFont",
        "TkIconFont",
        "TkTooltipFont",
    )
    for font_name in named_fonts:
        try:
            tkfont.nametofont(font_name).configure(family=UI_FONT_FAMILY)
        except Exception:
            continue

    return UI_FONT_FAMILY


configure_text_runtime()

import customtkinter as ctk


def write_startup_log(message):
    try:
        with open(get_log_path(), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except OSError:
        pass


write_startup_log("Module import started")

# UI theme
ctk.set_appearance_mode("Light")
ctk.set_default_color_theme("blue")
if ctk.ThemeManager.theme.get("CTkFont"):
    ctk.ThemeManager.theme["CTkFont"]["family"] = fallback_ui_font_family()
write_startup_log("CustomTkinter theme configured")

# --- Auto Update Configuration ---
CURRENT_VERSION = "2.1.0"
GITHUB_REPO_URL = "https://github.com/hairuhi/4k"
GITHUB_API_RELEASE_URL = "https://api.github.com/repos/hairuhi/4k/releases/latest"
VERSION_URL = f"{GITHUB_REPO_URL.replace('github.com', 'raw.githubusercontent.com')}/main/version.txt"
DOWNLOAD_URL = f"{GITHUB_REPO_URL}/releases/download/latest/Py4KDownloader.zip"
DOWNLOAD_SHA256_URL = f"{DOWNLOAD_URL}.sha256"

# --- Sky-Blue Color Palette (Light, Dark) ---
C_BG = ("#F0F9FF", "#0B1628")
C_HEADER = ("#FFFFFF", "#0F1E36")
C_TABBAR = ("#E0F2FE", "#122642")
C_CARD = ("#FFFFFF", "#15253E")
C_CARD_ALT = ("#F8FCFF", "#102038")
C_BORDER = ("#BAE6FD", "#1E3A5F")
C_TEXT = ("#0F172A", "#F0F9FF")
C_MUTED = ("#64748B", "#94A3B8")
C_ACCENT = ("#0EA5E9", "#38BDF8")
C_ACCENT_HOVER = ("#0284C7", "#0EA5E9")
C_PRIMARY = ("#0284C7", "#0EA5E9")
C_PRIMARY_HOVER = ("#0369A1", "#0284C7")
C_SUCCESS = ("#0D9488", "#14B8A6")
C_SUCCESS_HOVER = ("#0F766E", "#0D9488")
C_DANGER = ("#E11D48", "#F43F5E")
C_DANGER_HOVER = ("#BE123C", "#E11D48")
C_NEUTRAL = ("#E0F2FE", "#1E3A5F")
C_NEUTRAL_HOVER = ("#BAE6FD", "#2A4B75")
C_NAV_ACTIVE = ("#0EA5E9", "#0284C7")
C_NAV_TEXT_ACTIVE = ("#FFFFFF", "#FFFFFF")
C_NAV_TEXT_INACTIVE = ("#0369A1", "#BAE6FD")
C_BADGE_BG = ("#E0F2FE", "#0C4A6E")
C_BADGE_TEXT = ("#0284C7", "#7DD3FC")


def _parse_version(version_str):
    cleaned = str(version_str or "").strip().lstrip("vV")
    parts = re.findall(r"\d+", cleaned)
    return tuple(int(p) for p in parts) if parts else (0,)


def _is_newer_version(latest, current):
    return _parse_version(latest) > _parse_version(current)


class DownloadItem(ctk.CTkFrame):
    def __init__(self, master, url, title="준비 중...", **kwargs):
        super().__init__(
            master,
            fg_color=C_CARD_ALT,
            border_width=1,
            border_color=C_BORDER,
            corner_radius=10,
            **kwargs,
        )
        self.url = url
        self.save_path = ""
        self.task = None
        self.output_path = ""
        self.is_finished = False

        self.grid_columnconfigure(0, weight=1)

        self.title_label = ctk.CTkLabel(
            self,
            text=title,
            anchor="w",
            justify="left",
            wraplength=260,
            font=ui_font(12, "bold"),
            text_color=C_TEXT,
        )
        self.title_label.grid(row=0, column=0, padx=12, pady=(10, 4), sticky="ew")

        self.progress_bar = ctk.CTkProgressBar(
            self, height=7, corner_radius=4, progress_color=C_ACCENT
        )
        self.progress_bar.grid(row=1, column=0, padx=12, pady=(2, 4), sticky="ew")
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(
            self,
            text="대기 중...",
            anchor="w",
            justify="left",
            wraplength=260,
            font=ui_font(11),
            text_color=C_MUTED,
        )
        self.status_label.grid(row=2, column=0, padx=12, pady=(0, 6), sticky="ew")

        self.cancel_btn = ctk.CTkButton(
            self,
            text="취소",
            height=28,
            corner_radius=7,
            font=ui_font(11, "bold"),
            fg_color=C_DANGER,
            hover_color=C_DANGER_HOVER,
            command=self.cancel_download,
        )
        self.cancel_btn.grid(row=3, column=0, padx=12, pady=(0, 10), sticky="ew")

        self.action_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.action_frame.grid(row=4, column=0, padx=12, pady=(0, 10), sticky="ew")
        self.action_frame.grid_columnconfigure((0, 1), weight=1)

        self.open_file_btn = ctk.CTkButton(
            self.action_frame,
            text="파일 위치",
            height=28,
            corner_radius=7,
            font=ui_font(11, "bold"),
            fg_color=C_ACCENT,
            hover_color=C_ACCENT_HOVER,
            command=self.open_file,
            state="disabled",
        )
        self.open_file_btn.grid(row=0, column=0, padx=(0, 4), sticky="ew")

        self.open_btn = ctk.CTkButton(
            self.action_frame,
            text="폴더 열기",
            height=28,
            corner_radius=7,
            font=ui_font(11, "bold"),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=self.open_folder,
            state="disabled",
        )
        self.open_btn.grid(row=0, column=1, padx=(4, 0), sticky="ew")
        self.action_frame.grid_remove()

        for widget in (self, self.title_label, self.status_label, self.progress_bar):
            widget.bind("<Double-Button-1>", lambda _event: self.open_file_or_folder())

    def update_progress(self, d):
        if d.get("status") == "downloading":
            pct_str = d.get("_percent_str", "0%").strip()
            cleaned = re.sub(r"\x1b\[[0-9;]*m", "", pct_str).replace("%", "").strip()
            try:
                self.progress_bar.set(max(0.0, min(1.0, float(cleaned) / 100.0)))
            except ValueError:
                pass
            speed = re.sub(r"\x1b\[[0-9;]*m", "", str(d.get("_speed_str", "-"))).strip()
            eta = re.sub(r"\x1b\[[0-9;]*m", "", str(d.get("_eta_str", "-"))).strip()
            pct = re.sub(r"\x1b\[[0-9;]*m", "", pct_str).strip()
            self.status_label.configure(text=f"{pct}  •  {speed}  •  남은 시간 {eta}")
            if self.title_label.cget("text") in ("준비 중...", "Processing...") and d.get("info_dict"):
                self.title_label.configure(text=d["info_dict"].get("title", "다운로드 중..."))
        elif d.get("status") == "finished":
            self.progress_bar.set(1)
            self.status_label.configure(text="병합 / 후처리 중...", text_color="#F59E0B")

    def set_complete(self, result):
        self.is_finished = True
        self.cancel_btn.grid_remove()
        if result.get("cancelled"):
            self.progress_bar.configure(progress_color=C_MUTED)
            self.status_label.configure(text="취소됨", text_color=C_MUTED)
            return
        if result.get("success"):
            self.progress_bar.configure(progress_color=C_SUCCESS)
            self.progress_bar.set(1)
            self.status_label.configure(text="완료됨", text_color=C_SUCCESS)
            if result.get("info"):
                self.title_label.configure(text=result["info"].get("title", "완료된 파일"))
            self.output_path = self._guess_output_path(result)
            self.open_btn.configure(state="normal")
            self.open_file_btn.configure(state="normal" if self.output_path else "disabled")
            self.action_frame.grid()
        else:
            self.progress_bar.configure(progress_color=C_DANGER)
            err = str(result.get("error") or "알 수 없는 오류").splitlines()[0]
            self.status_label.configure(text=f"오류: {err}", text_color="#F87171")

    def set_save_path(self, path):
        self.save_path = path

    def set_task(self, task):
        self.task = task

    def cancel_download(self):
        if self.task:
            self.task.cancel()
        self.cancel_btn.configure(state="disabled", text="취소 중...")
        self.status_label.configure(text="취소 요청됨...", text_color=C_MUTED)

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


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self._write_startup_log("App init started")
        self._write_startup_log(f"UI font configured: {configure_ui_fonts(self)}")

        self.config_manager = ConfigManager()
        self.config_manager.save_config()
        ctk.set_appearance_mode(self.config_manager.get_appearance_mode())
        self.screen_recorder = ScreenRecorder()
        self.download_manager = DownloadManager(max_workers=3)

        self.title(f"Py 4K Downloader Ultimate  v{CURRENT_VERSION}")
        self.geometry("1080x730")
        self.minsize(920, 620)
        self.configure(fg_color=C_BG)

        self.download_items = []
        self.save_path_entries = []
        self.nav_buttons = {}
        self.pages = {}
        self.active_module = None
        self._update_checking = False

        # Root layout: Row 0 = Header, Row 1 = Sky Tab Bar, Row 2 = Body (Main | Queue)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=0)
        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)

        self._build_header()
        self._build_top_tabs_and_pages()
        self._build_queue_panel()

        self.check_for_update_async(manual=False)
        self.after(150, self._ensure_window_visible)
        self.after(600, self._ensure_window_visible)
        self._write_startup_log("App init completed")

    def _build_header(self):
        header = ctk.CTkFrame(
            self,
            height=60,
            corner_radius=0,
            fg_color=C_HEADER,
            border_width=1,
            border_color=C_BORDER,
        )
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.grid(row=0, column=0, padx=20, pady=12, sticky="w")

        ctk.CTkLabel(
            brand,
            text="Py 4K Downloader",
            font=ui_font(17, "bold"),
            text_color=C_TEXT,
        ).pack(side="left")

        self.version_badge = ctk.CTkLabel(
            brand,
            text=f"v{CURRENT_VERSION}",
            font=ui_font(11, "bold"),
            text_color=C_BADGE_TEXT,
            fg_color=C_BADGE_BG,
            corner_radius=6,
            padx=8,
            pady=2,
        )
        self.version_badge.pack(side="left", padx=(10, 0))

        actions = ctk.CTkFrame(header, fg_color="transparent")
        actions.grid(row=0, column=2, padx=16, pady=10, sticky="e")

        self.update_btn = ctk.CTkButton(
            actions,
            text="업데이트 확인",
            width=112,
            height=34,
            corner_radius=8,
            font=ui_font(12, "bold"),
            fg_color=C_ACCENT,
            hover_color=C_ACCENT_HOVER,
            command=lambda: self.check_for_update_async(manual=True),
        )
        self.update_btn.pack(side="left", padx=4)

        self.retry_btn = ctk.CTkButton(
            actions,
            text="실패 재시도",
            width=96,
            height=34,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=self.retry_failed_downloads,
        )
        self.retry_btn.pack(side="left", padx=4)

        self.log_btn = ctk.CTkButton(
            actions,
            text="로그 보기",
            width=84,
            height=34,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=self.open_logs,
        )
        self.log_btn.pack(side="left", padx=4)

        self.theme_btn = ctk.CTkButton(
            actions,
            text="테마 전환",
            width=84,
            height=34,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=self.toggle_theme,
        )
        self.theme_btn.pack(side="left", padx=4)

        self.settings_btn = ctk.CTkButton(
            actions,
            text="설정",
            width=68,
            height=34,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=self.open_settings,
        )
        self.settings_btn.pack(side="left", padx=(4, 0))

    def _build_top_tabs_and_pages(self):
        self.tab_bar = ctk.CTkFrame(
            self,
            fg_color=C_TABBAR,
            border_width=1,
            border_color=C_BORDER,
            corner_radius=12,
        )
        self.tab_bar.grid(row=1, column=0, columnspan=2, padx=16, pady=(12, 4), sticky="ew")

        self.content_container = ctk.CTkFrame(self, fg_color="transparent")
        self.content_container.grid(row=2, column=0, padx=(16, 8), pady=(8, 14), sticky="nsew")
        self.content_container.grid_rowconfigure(0, weight=1)
        self.content_container.grid_columnconfigure(0, weight=1)

        module_defs = [
            (
                "Video URL",
                "동영상 주소",
                lambda p: self.setup_downloader_page(
                    p, "동영상 주소", show_cookie_option=True, is_universal=True
                ),
            ),
            ("YouTube Channel", "채널 / 재생목록", lambda p: self.setup_channel_page(p)),
            ("Udemy", "Udemy", lambda p: self.setup_downloader_page(p, "Udemy", show_cookie_option=True)),
            ("ScreenRecorder", "화면 녹화", lambda p: self.setup_screen_recorder_page(p)),
        ]

        first_enabled = None
        for mod_key, label, setup_func in module_defs:
            if not self.config_manager.get_module_status(mod_key):
                continue
            if first_enabled is None:
                first_enabled = mod_key

            btn = ctk.CTkButton(
                self.tab_bar,
                text=label,
                height=38,
                corner_radius=9,
                font=ui_font(13),
                fg_color="transparent",
                hover_color=C_NEUTRAL_HOVER,
                text_color=C_NAV_TEXT_INACTIVE,
                command=lambda k=mod_key: self.select_module(k),
            )
            btn.pack(side="left", padx=4, pady=6)
            self.nav_buttons[mod_key] = btn

            page = ctk.CTkScrollableFrame(self.content_container, fg_color="transparent")
            page.grid(row=0, column=0, sticky="nsew")
            page.grid_columnconfigure(0, weight=1)
            setup_func(page)
            page.grid_remove()
            self.pages[mod_key] = page

        if first_enabled:
            self.select_module(first_enabled)

    def _build_queue_panel(self):
        queue_wrapper = ctk.CTkFrame(
            self,
            fg_color=C_CARD,
            border_width=1,
            border_color=C_BORDER,
            corner_radius=12,
        )
        queue_wrapper.grid(row=2, column=1, padx=(8, 16), pady=(8, 14), sticky="nsew")
        queue_wrapper.grid_rowconfigure(1, weight=1)
        queue_wrapper.grid_columnconfigure(0, weight=1)

        q_header = ctk.CTkFrame(queue_wrapper, fg_color="transparent")
        q_header.grid(row=0, column=0, padx=14, pady=(12, 6), sticky="ew")
        q_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            q_header,
            text="다운로드 대기열",
            font=ui_font(14, "bold"),
            text_color=C_TEXT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            q_header,
            text="완료 정리",
            width=74,
            height=26,
            corner_radius=6,
            font=ui_font(11),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=self.clear_completed_items,
        ).grid(row=0, column=1, sticky="e")

        self.scroll_frame = ctk.CTkScrollableFrame(queue_wrapper, fg_color="transparent")
        self.scroll_frame.grid(row=1, column=0, padx=6, pady=(0, 8), sticky="nsew")
        self.scroll_frame.grid_columnconfigure(0, weight=1)

    def select_module(self, mod_key):
        if mod_key not in self.pages:
            return
        for key, page in self.pages.items():
            if key == mod_key:
                page.grid()
            else:
                page.grid_remove()
        for key, btn in self.nav_buttons.items():
            if key == mod_key:
                btn.configure(
                    fg_color=C_NAV_ACTIVE,
                    hover_color=C_ACCENT_HOVER,
                    text_color=C_NAV_TEXT_ACTIVE,
                    font=ui_font(13, "bold"),
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    hover_color=C_NEUTRAL_HOVER,
                    text_color=C_NAV_TEXT_INACTIVE,
                    font=ui_font(13),
                )
        self.active_module = mod_key

    def _make_card(self, parent, title=None):
        card = ctk.CTkFrame(
            parent,
            fg_color=C_CARD,
            border_width=1,
            border_color=C_BORDER,
            corner_radius=12,
        )
        card.grid_columnconfigure(0, weight=1)
        if title:
            ctk.CTkLabel(
                card,
                text=title,
                font=ui_font(12, "bold"),
                text_color=C_MUTED,
                anchor="w",
            ).grid(row=0, column=0, padx=16, pady=(12, 6), sticky="w")
        return card

    def _make_save_path_row(self, parent, row_idx):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.grid(row=row_idx, column=0, padx=16, pady=(0, 14), sticky="ew")
        row.grid_columnconfigure(0, weight=1)

        path_entry = ctk.CTkEntry(
            row,
            height=36,
            corner_radius=8,
            placeholder_text="저장할 폴더 경로를 선택하세요",
            font=ui_font(12),
        )
        path_entry.insert(0, self.config_manager.get_default_save_path())
        path_entry.grid(row=0, column=0, padx=(0, 8), sticky="ew")
        self.save_path_entries.append(path_entry)

        ctk.CTkButton(
            row,
            text="폴더 찾아보기",
            width=104,
            height=36,
            corner_radius=8,
            font=ui_font(12, "bold"),
            fg_color=C_ACCENT,
            hover_color=C_ACCENT_HOVER,
            command=lambda e=path_entry: self.browse_path(e, sync_default=True),
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            row,
            text="열기",
            width=56,
            height=36,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=lambda e=path_entry: self._open_existing_dir(e.get()),
        ).grid(row=0, column=2)

        return path_entry

    def _paste_to_entry(self, entry_widget):
        try:
            text = self.clipboard_get().strip()
        except Exception:
            text = ""
        if text:
            entry_widget.delete(0, "end")
            entry_widget.insert(0, text)

    def _open_existing_dir(self, path):
        if not path:
            return
        if not os.path.exists(path):
            try:
                os.makedirs(path, exist_ok=True)
            except OSError as exc:
                messagebox.showerror("폴더 열기 실패", str(exc))
                return
        self._open_path(path)

    def setup_downloader_page(self, page, name, show_cookie_option=False, is_universal=False):
        page_title = "동영상 주소 다운로드" if is_universal else f"{name} 다운로드"
        url_card_title = "동영상 주소 (URL)" if is_universal else f"{name} 주소 (URL)"
        url_placeholder = (
            "YouTube, X(Twitter), 강의, 스트리밍 등 어떤 동영상 주소든 붙여넣으세요..."
            if is_universal
            else f"{name} 영상 URL을 붙여넣으세요..."
        )
        cta_text = "다운로드 시작" if is_universal else f"{name} 다운로드 시작"

        ctk.CTkLabel(
            page,
            text=page_title,
            font=ui_font(20, "bold"),
            text_color=C_TEXT,
            anchor="w",
        ).grid(row=0, column=0, padx=4, pady=(2, 12), sticky="w")

        # 1) URL Card
        url_card = self._make_card(page, url_card_title)
        url_card.grid(row=1, column=0, pady=(0, 12), sticky="ew")

        url_row = ctk.CTkFrame(url_card, fg_color="transparent")
        url_row.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="ew")
        url_row.grid_columnconfigure(0, weight=1)

        url_entry = ctk.CTkEntry(
            url_row,
            height=38,
            corner_radius=8,
            placeholder_text=url_placeholder,
            font=ui_font(12),
        )
        url_entry.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        ctk.CTkButton(
            url_row,
            text="붙여넣기",
            width=76,
            height=38,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=lambda e=url_entry: self._paste_to_entry(e),
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            url_row,
            text="지우기",
            width=60,
            height=38,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=lambda e=url_entry: e.delete(0, "end"),
        ).grid(row=0, column=2)

        # 2) Format & Quality Card
        opt_card = self._make_card(page, "형식 및 화질")
        opt_card.grid(row=2, column=0, pady=(0, 12), sticky="ew")

        opt_row = ctk.CTkFrame(opt_card, fg_color="transparent")
        opt_row.grid(row=1, column=0, padx=16, pady=(0, 14), sticky="ew")

        type_var = ctk.StringVar(value="video")
        ctk.CTkRadioButton(opt_row, text="영상 (MP4)", variable=type_var, value="video", font=ui_font(12)).pack(
            side="left", padx=(0, 16)
        )
        ctk.CTkRadioButton(opt_row, text="오디오 (MP3)", variable=type_var, value="audio", font=ui_font(12)).pack(
            side="left", padx=(0, 20)
        )

        ctk.CTkLabel(opt_row, text="화질:", font=ui_font(12), text_color=C_MUTED).pack(side="left", padx=(0, 6))
        res_option = ctk.CTkOptionMenu(
            opt_row, values=["Best", "2160", "1440", "1080", "720", "480"], width=100, height=32, font=ui_font(12)
        )
        res_option.pack(side="left", padx=(0, 18))

        sub_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opt_row, text="자막 포함 (KO/EN)", variable=sub_var, font=ui_font(12)).pack(side="left")

        next_row = 3
        cookie_var = ctk.BooleanVar(value=False)
        cookie_path_entry = None
        auth_method_var = None
        browser_combo = None

        # 3) Auth Card
        if show_cookie_option:
            auth_card = self._make_card(page, "인증 / 쿠키 설정 (로그인 필요 시)")
            auth_card.grid(row=next_row, column=0, pady=(0, 12), sticky="ew")
            next_row += 1

            auth_method_var = ctk.StringVar(value="none")

            radio_row = ctk.CTkFrame(auth_card, fg_color="transparent")
            radio_row.grid(row=1, column=0, padx=16, pady=(0, 10), sticky="w")

            ctk.CTkRadioButton(
                radio_row, text="쿠키 사용 안 함", variable=auth_method_var, value="none", font=ui_font(12)
            ).pack(side="left", padx=(0, 16))
            ctk.CTkRadioButton(
                radio_row, text="브라우저 쿠키", variable=auth_method_var, value="browser", font=ui_font(12)
            ).pack(side="left", padx=(0, 16))
            ctk.CTkRadioButton(
                radio_row, text="cookies.txt 파일", variable=auth_method_var, value="file", font=ui_font(12)
            ).pack(side="left")

            detail_row = ctk.CTkFrame(auth_card, fg_color="transparent")
            detail_row.grid(row=2, column=0, padx=16, pady=(0, 14), sticky="ew")
            detail_row.grid_columnconfigure(2, weight=1)

            ctk.CTkLabel(detail_row, text="브라우저:", font=ui_font(12), text_color=C_MUTED).grid(
                row=0, column=0, padx=(0, 6)
            )
            browser_combo = ctk.CTkOptionMenu(
                detail_row,
                values=["chrome", "edge", "firefox", "whale"],
                width=105,
                height=34,
                font=ui_font(12),
                command=lambda _v: auth_method_var.set("browser"),
            )
            browser_combo.grid(row=0, column=1, padx=(0, 12))

            cookie_path_entry = ctk.CTkEntry(
                detail_row,
                height=34,
                corner_radius=8,
                placeholder_text="cookies.txt 파일 경로",
                font=ui_font(12),
            )
            cookie_path_entry.grid(row=0, column=2, padx=(0, 8), sticky="ew")

            ctk.CTkButton(
                detail_row,
                text="파일 찾아보기",
                width=104,
                height=34,
                corner_radius=8,
                font=ui_font(12),
                fg_color=C_NEUTRAL,
                hover_color=C_NEUTRAL_HOVER,
                text_color=C_TEXT,
                command=lambda e=cookie_path_entry, a=auth_method_var: self.browse_cookie_file(e, a),
            ).grid(row=0, column=3)

        # 4) Save Path Card
        save_card = self._make_card(page, "저장 위치")
        save_card.grid(row=next_row, column=0, pady=(0, 12), sticky="ew")
        next_row += 1
        path_entry = self._make_save_path_row(save_card, 1)

        # 5) Optional hint
        if is_universal:
            ctk.CTkLabel(
                page,
                text="YouTube, X, Instagram, TikTok 등 다양한 사이트의 동영상 주소를 자동 인식하여 다운로드합니다. 로그인이 필요한 사이트만 쿠키 설정을 사용하세요.",
                anchor="w",
                justify="left",
                wraplength=520,
                font=ui_font(11),
                text_color=C_MUTED,
            ).grid(row=next_row, column=0, padx=4, pady=(0, 8), sticky="ew")
            next_row += 1

        # 6) Primary CTA Button
        ctk.CTkButton(
            page,
            text=cta_text,
            height=46,
            corner_radius=10,
            font=ui_font(14, "bold"),
            fg_color=C_PRIMARY,
            hover_color=C_PRIMARY_HOVER,
            command=lambda: self.add_download(
                url_entry,
                type_var,
                res_option,
                sub_var,
                cookie_var,
                path_entry,
                auth_method_var,
                cookie_path_entry,
                browser_combo,
            ),
        ).grid(row=next_row, column=0, pady=(4, 12), sticky="ew")

    def setup_channel_page(self, page):
        ctk.CTkLabel(
            page,
            text="YouTube 채널 / 재생목록 일괄 다운로드",
            font=ui_font(20, "bold"),
            text_color=C_TEXT,
            anchor="w",
        ).grid(row=0, column=0, padx=4, pady=(2, 12), sticky="w")

        # 1) URL + Range Card
        url_card = self._make_card(page, "채널 / 재생목록 주소 및 범위")
        url_card.grid(row=1, column=0, pady=(0, 12), sticky="ew")

        url_row = ctk.CTkFrame(url_card, fg_color="transparent")
        url_row.grid(row=1, column=0, padx=16, pady=(0, 10), sticky="ew")
        url_row.grid_columnconfigure(0, weight=1)

        url_entry = ctk.CTkEntry(
            url_row,
            height=38,
            corner_radius=8,
            placeholder_text="채널 또는 재생목록 URL을 붙여넣으세요...",
            font=ui_font(12),
        )
        url_entry.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        ctk.CTkButton(
            url_row,
            text="붙여넣기",
            width=76,
            height=38,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=lambda e=url_entry: self._paste_to_entry(e),
        ).grid(row=0, column=1)

        range_row = ctk.CTkFrame(url_card, fg_color="transparent")
        range_row.grid(row=2, column=0, padx=16, pady=(0, 14), sticky="w")

        ctk.CTkLabel(range_row, text="시작 번호:", font=ui_font(12), text_color=C_MUTED).pack(side="left", padx=(0, 6))
        start_entry = ctk.CTkEntry(range_row, width=64, height=32, font=ui_font(12))
        start_entry.insert(0, "1")
        start_entry.pack(side="left", padx=(0, 18))

        ctk.CTkLabel(range_row, text="가져올 개수:", font=ui_font(12), text_color=C_MUTED).pack(side="left", padx=(0, 6))
        count_entry = ctk.CTkEntry(range_row, width=64, height=32, font=ui_font(12))
        count_entry.insert(0, "10")
        count_entry.pack(side="left")

        # 2) Format & Auth Card
        opt_card = self._make_card(page, "형식 및 인증")
        opt_card.grid(row=2, column=0, pady=(0, 12), sticky="ew")

        opt_row = ctk.CTkFrame(opt_card, fg_color="transparent")
        opt_row.grid(row=1, column=0, padx=16, pady=(0, 10), sticky="w")

        type_var = ctk.StringVar(value="video")
        ctk.CTkRadioButton(opt_row, text="영상 (MP4)", variable=type_var, value="video", font=ui_font(12)).pack(
            side="left", padx=(0, 16)
        )
        ctk.CTkRadioButton(opt_row, text="오디오 (MP3)", variable=type_var, value="audio", font=ui_font(12)).pack(
            side="left", padx=(0, 18)
        )
        res_option = ctk.CTkOptionMenu(
            opt_row, values=["Best", "2160", "1440", "1080", "720", "480"], width=100, height=32, font=ui_font(12)
        )
        res_option.pack(side="left", padx=(0, 16))
        sub_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opt_row, text="자막 포함", variable=sub_var, font=ui_font(12)).pack(side="left")

        auth_row = ctk.CTkFrame(opt_card, fg_color="transparent")
        auth_row.grid(row=2, column=0, padx=16, pady=(0, 14), sticky="ew")
        auth_row.grid_columnconfigure(2, weight=1)

        channel_cookie_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(auth_row, text="브라우저 쿠키", variable=channel_cookie_var, font=ui_font(12)).grid(
            row=0, column=0, padx=(0, 8)
        )
        channel_browser_combo = ctk.CTkOptionMenu(
            auth_row, values=["chrome", "edge", "firefox", "whale"], width=100, height=32, font=ui_font(12)
        )
        channel_browser_combo.grid(row=0, column=1, padx=(0, 12))

        channel_cookie_file_entry = ctk.CTkEntry(
            auth_row, height=32, corner_radius=8, placeholder_text="또는 cookies.txt 선택", font=ui_font(12)
        )
        channel_cookie_file_entry.grid(row=0, column=2, padx=(0, 8), sticky="ew")

        ctk.CTkButton(
            auth_row,
            text="파일 찾아보기",
            width=104,
            height=32,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=lambda e=channel_cookie_file_entry: self.browse_file(e),
        ).grid(row=0, column=3)

        # 3) Save Path Card
        save_card = self._make_card(page, "저장 위치")
        save_card.grid(row=3, column=0, pady=(0, 12), sticky="ew")
        path_entry = self._make_save_path_row(save_card, 1)

        # 4) Action Button
        ctk.CTkButton(
            page,
            text="목록 불러오기 및 일괄 다운로드",
            height=46,
            corner_radius=10,
            font=ui_font(14, "bold"),
            fg_color=C_PRIMARY,
            hover_color=C_PRIMARY_HOVER,
            command=lambda: self.process_channel_download(
                url_entry,
                start_entry,
                count_entry,
                type_var,
                res_option,
                sub_var,
                path_entry,
                channel_cookie_var,
                channel_browser_combo,
                channel_cookie_file_entry,
            ),
        ).grid(row=4, column=0, pady=(4, 12), sticky="ew")

    def setup_screen_recorder_page(self, page):
        ctk.CTkLabel(
            page,
            text="화면 녹화 (전체 화면 + 시스템 오디오)",
            font=ui_font(20, "bold"),
            text_color=C_TEXT,
            anchor="w",
        ).grid(row=0, column=0, padx=4, pady=(2, 12), sticky="w")

        # 1) Save Path Card
        save_card = self._make_card(page, "녹화 파일 저장 위치")
        save_card.grid(row=1, column=0, pady=(0, 12), sticky="ew")
        path_entry = self._make_save_path_row(save_card, 1)

        # 2) Audio Device Card
        audio_card = self._make_card(page, "오디오 장치 (WASAPI 시스템 오디오 / 마이크)")
        audio_card.grid(row=2, column=0, pady=(0, 12), sticky="ew")

        sr_config = self.config_manager.get_screen_recorder_config()
        self.audio_devices = ["No audio"] + self.screen_recorder.get_audio_devices()
        if not sr_config.get("system_audio_default_v1"):
            sr_config["audio_device"] = SYSTEM_AUDIO
            sr_config["system_audio_default_v1"] = True
            self.config_manager.save_config()
        preferred_audio = sr_config.get("audio_device") or self._pick_default_audio_device(self.audio_devices)
        if preferred_audio not in self.audio_devices:
            preferred_audio = self._pick_default_audio_device(self.audio_devices)
        self.rec_audio_var = ctk.StringVar(value=preferred_audio)

        audio_row = ctk.CTkFrame(audio_card, fg_color="transparent")
        audio_row.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        audio_row.grid_columnconfigure(0, weight=1)

        self.audio_menu = ctk.CTkOptionMenu(
            audio_row,
            values=self.audio_devices,
            variable=self.rec_audio_var,
            height=36,
            font=ui_font(12),
        )
        self.audio_menu.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        self.audio_refresh_btn = ctk.CTkButton(
            audio_row,
            text="새로고침",
            width=84,
            height=36,
            corner_radius=8,
            font=ui_font(12),
            fg_color=C_NEUTRAL,
            hover_color=C_NEUTRAL_HOVER,
            text_color=C_TEXT,
            command=self._refresh_rec_audio_devices,
        )
        self.audio_refresh_btn.grid(row=0, column=1)

        ctk.CTkLabel(
            audio_card,
            text="System audio: 스피커/헤드폰에서 재생되는 컴퓨터 소리를 녹음합니다.\n마이크 음성을 녹음할 때만 마이크 장치를 선택하세요.",
            justify="left",
            anchor="w",
            font=ui_font(11),
            text_color=C_MUTED,
        ).grid(row=2, column=0, padx=16, pady=(0, 14), sticky="ew")

        # 3) Recording Controls Card
        ctrl_card = self._make_card(page, "녹화 제어")
        ctrl_card.grid(row=3, column=0, pady=(0, 12), sticky="ew")

        self.record_status = ctk.CTkLabel(
            ctrl_card,
            text="대기 중",
            font=ui_font(15, "bold"),
            text_color=C_MUTED,
        )
        self.record_status.grid(row=1, column=0, padx=16, pady=(4, 10))

        self.record_btn = ctk.CTkButton(
            ctrl_card,
            text="녹화 시작",
            height=48,
            corner_radius=10,
            font=ui_font(15, "bold"),
            fg_color=C_DANGER,
            hover_color=C_DANGER_HOVER,
            command=lambda: self.toggle_recording(path_entry),
        )
        self.record_btn.grid(row=2, column=0, padx=16, pady=(0, 16), sticky="ew")

    # --- Theme & Utility ---
    def toggle_theme(self):
        current = ctk.get_appearance_mode()
        new_mode = "Light" if current == "Dark" else "Dark"
        ctk.set_appearance_mode(new_mode)
        self.config_manager.set_appearance_mode(new_mode)

    def clear_completed_items(self):
        kept = []
        for item in self.download_items:
            if item.is_finished:
                item.destroy()
            else:
                kept.append(item)
        self.download_items = kept

    def _write_startup_log(self, message):
        write_startup_log(message)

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
            messagebox.showinfo("재시도", "다운로드 기록이 아직 없습니다.")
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
            messagebox.showinfo("재시도", "실패한 항목이 없습니다.")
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
        messagebox.showinfo("재시도", f"실패한 {len(retry_records)}개 항목을 대기열에 다시 추가했습니다.")

    def _ensure_window_visible(self):
        try:
            self.update_idletasks()
            self.state("normal")
            self.deiconify()
            self.lift()
            self.attributes("-topmost", True)
            self.after(250, lambda: self.attributes("-topmost", False))
            self.focus_force()
            hwnd = self.winfo_id()
            if os.name == "nt" and hwnd:
                user32 = ctypes.windll.user32
                user32.ShowWindow(hwnd, 9)
                user32.SetForegroundWindow(hwnd)
            width = 1080
            height = 730
            screen_w = self.winfo_screenwidth()
            screen_h = self.winfo_screenheight()
            x = max((screen_w - width) // 2, 0)
            y = max((screen_h - height) // 2, 0)
            self.geometry(f"{width}x{height}+{x}+{y}")
            self._write_startup_log("Window visibility refresh executed")
        except Exception as e:
            self._write_startup_log(f"Window visibility refresh failed: {e}")

    # --- Update Checker & Updater ---
    def check_for_update_async(self, manual=False):
        if self._update_checking:
            return
        self._update_checking = True
        if manual and hasattr(self, "update_btn"):
            self.update_btn.configure(state="disabled", text="확인 중...")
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
                    self.after(
                        0,
                        lambda: messagebox.showwarning(
                            "업데이트 확인",
                            "GitHub에서 최신 버전 정보를 가져올 수 없습니다.\n인터넷 연결을 확인한 뒤 다시 시도해 주세요.",
                        ),
                    )
                return

            if _is_newer_version(latest_version, CURRENT_VERSION):
                self.after(
                    0,
                    lambda: self.prompt_update(latest_version, release_url, zip_url, sha_url),
                )
            elif manual:
                self.after(
                    0,
                    lambda: messagebox.showinfo(
                        "업데이트 확인",
                        f"현재 최신 버전(v{CURRENT_VERSION})을 사용 중입니다.",
                    ),
                )
        except Exception as e:
            if manual:
                self.after(0, lambda err=str(e): messagebox.showerror("업데이트 확인 실패", err))
        finally:
            self._update_checking = False
            self.after(0, lambda: self.update_btn.configure(state="normal", text="업데이트 확인"))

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
        self.update_btn.configure(
            text=f"업데이트 (v{version})",
            fg_color=C_SUCCESS,
            hover_color=C_SUCCESS_HOVER,
        )
        if messagebox.askyesno(
            "업데이트 가능",
            f"새 버전 (v{version})이 있습니다. (현재: v{CURRENT_VERSION})\n지금 업데이트하시겠습니까?",
        ):
            if getattr(sys, "frozen", False) and sys.platform == "win32":
                self.update_btn.configure(state="disabled", text="업데이트 중...")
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
                self.after(
                    0,
                    lambda: (
                        messagebox.showinfo(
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
            self.after(0, self.quit)
        except Exception as e:
            self.after(
                0,
                lambda err=str(e): (
                    self.update_btn.configure(state="normal", text="업데이트 확인"),
                    messagebox.showerror("업데이트 실패", err),
                ),
            )

    # --- Browse Helpers ---
    def browse_file(self, entry_widget):
        path = filedialog.askopenfilename(
            title="cookies.txt 파일 선택",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            entry_widget.delete(0, "end")
            entry_widget.insert(0, path)

    def browse_cookie_file(self, entry_widget, auth_method_var):
        path = filedialog.askopenfilename(
            title="cookies.txt 파일 선택",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            entry_widget.delete(0, "end")
            entry_widget.insert(0, path)
            if auth_method_var is not None:
                auth_method_var.set("file")

    def browse_path(self, entry_widget, sync_default=False):
        initial = entry_widget.get().strip()
        if not initial or not os.path.isdir(initial):
            initial = self.config_manager.get_default_save_path()
        path = filedialog.askdirectory(title="저장 폴더 선택", initialdir=initial if os.path.isdir(initial) else None)
        if path:
            entry_widget.delete(0, "end")
            entry_widget.insert(0, path)
            if sync_default:
                self.config_manager.set_default_save_path(path)

    # --- Screen Recorder Controls ---
    def _refresh_rec_audio_devices(self):
        current = self.rec_audio_var.get()
        devices = ["No audio"] + self.screen_recorder.get_audio_devices()
        self.audio_menu.configure(values=devices)
        if current in devices:
            self.rec_audio_var.set(current)
        else:
            self.rec_audio_var.set(self._pick_default_audio_device(devices))

    def _pick_default_audio_device(self, devices):
        if SYSTEM_AUDIO in devices:
            return SYSTEM_AUDIO
        for device in devices:
            if "blackhole" in device.casefold():
                return device
        return devices[0] if devices else "No audio"

    def toggle_recording(self, path_entry):
        if self.screen_recorder.is_recording:
            self.screen_recorder.stop_recording()
            self.record_btn.configure(text="저장 중...", state="disabled", fg_color=C_NEUTRAL, hover_color=C_NEUTRAL)
            self.record_status.configure(text="녹화 파일 저장 중...", text_color="#F59E0B")
        else:
            save_dir = path_entry.get().strip() or self.config_manager.get_default_save_path()
            if not os.path.exists(save_dir):
                os.makedirs(save_dir, exist_ok=True)
            self.config_manager.set_default_save_path(save_dir)

            filename = f"ScreenRecord_{int(time.time())}.mp4"
            filepath = os.path.join(save_dir, filename)

            audio_device = self.rec_audio_var.get()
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
                self.record_btn.configure(text="녹화 중지", fg_color="#475569", hover_color="#334155")
                self.record_status.configure(text="녹화 중... 중지 버튼을 누르면 저장됩니다.", text_color=C_DANGER)
                self.audio_menu.configure(state="disabled")
                self.audio_refresh_btn.configure(state="disabled")
                self.after(500, self.check_recording_saved)
            else:
                messagebox.showerror("오류", "녹화를 시작할 수 없습니다.")

    def check_recording_saved(self):
        if not self.screen_recorder.is_recording:
            self.record_btn.configure(text="녹화 시작", fg_color=C_DANGER, hover_color=C_DANGER_HOVER, state="normal")
            self.audio_menu.configure(state="normal")
            self.audio_refresh_btn.configure(state="normal")
            if not self.screen_recorder.last_success:
                self.record_status.configure(text="녹화 실패", text_color=C_DANGER)
                messagebox.showerror(
                    "녹화 실패", self.screen_recorder.last_error or "재생 가능한 녹화 파일을 저장하지 못했습니다."
                )
                return
            self.record_status.configure(text="녹화 저장 완료", text_color=C_SUCCESS)

            output_path = self.screen_recorder.last_output_path
            if output_path and os.path.exists(output_path):
                item = DownloadItem(self.scroll_frame, url=output_path, title=os.path.basename(output_path))
                if self.download_items:
                    item.pack(fill="x", padx=6, pady=5, before=self.download_items[0])
                else:
                    item.pack(fill="x", padx=6, pady=5)
                self.download_items.insert(0, item)
                item.set_save_path(os.path.dirname(output_path))
                item.set_complete(
                    {"success": True, "info": {"title": os.path.basename(output_path), "filepath": output_path}}
                )
                self._append_download_log(f"recording saved: {output_path}")
        else:
            self.after(1000, self.check_recording_saved)

    # --- Channel & Single Downloads ---
    def process_channel_download(
        self,
        url_entry,
        start_entry,
        count_entry,
        type_var,
        res_option,
        sub_var,
        path_entry,
        channel_cookie_var,
        channel_browser_combo,
        channel_cookie_file_entry,
    ):
        url = url_entry.get().strip()
        if not url:
            messagebox.showerror("오류", "채널 또는 재생목록 URL을 입력해 주세요.")
            return

        try:
            start_idx = int(start_entry.get())
            count = int(count_entry.get())
            if start_idx < 1 or count < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("오류", "시작 번호와 개수는 1 이상의 숫자여야 합니다.")
            return

        save_path = path_entry.get().strip() or self.config_manager.get_default_save_path()
        os.makedirs(save_path, exist_ok=True)
        self.config_manager.set_default_save_path(save_path)

        cookie_file = channel_cookie_file_entry.get().strip() or None
        if cookie_file and not os.path.exists(cookie_file):
            messagebox.showerror("오류", "선택한 cookies.txt 파일을 찾을 수 없습니다.")
            return

        res_val = res_option.get()
        resolution = None if res_val == "Best" else res_val
        options = {
            "save_path": save_path,
            "type": type_var.get(),
            "resolution": resolution,
            "subtitles": sub_var.get(),
            "cookies_browser": channel_browser_combo.get() if channel_cookie_var.get() and not cookie_file else None,
            "cookie_file": cookie_file,
        }

        threading.Thread(target=self._fetch_channel_thread, args=(url, start_idx, count, options), daemon=True).start()

    def _fetch_channel_thread(self, url, start, count, options):
        end = start + count - 1
        from core import DownloaderCore

        temp_core = DownloaderCore()
        entries = temp_core.get_channel_videos(url, start=start, end=end, options=options)

        if not entries:
            self.after(0, lambda: messagebox.showinfo("안내", "가져올 영상을 찾지 못했습니다."))
            return

        for entry in entries:
            vid_url = entry.get("url") or entry.get("webpage_url")
            if not vid_url and entry.get("id"):
                vid_url = f"https://www.youtube.com/watch?v={entry.get('id')}"
            if vid_url:
                title = entry.get("title", "제목 없음")
                self.after(0, lambda u=vid_url, t=title: self._add_download_task(u, options, title=t))

        self.after(
            0, lambda n=len(entries): messagebox.showinfo("완료", f"{n}개 영상을 다운로드 대기열에 추가했습니다.")
        )

    def add_download(
        self,
        url_entry,
        type_var,
        res_option,
        sub_var,
        cookie_var,
        path_entry,
        auth_method_var=None,
        cookie_path_entry=None,
        browser_combo=None,
    ):
        url = url_entry.get().strip()
        if not url:
            messagebox.showerror("오류", "다운로드할 URL을 입력해 주세요.")
            return

        save_path = path_entry.get().strip() or self.config_manager.get_default_save_path()
        try:
            os.makedirs(save_path, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("저장 경로 오류", str(exc))
            return
        self.config_manager.set_default_save_path(save_path)

        res_val = res_option.get()
        resolution = None if res_val == "Best" else res_val

        cookies_browser = None
        cookie_file = None

        if auth_method_var:
            method = auth_method_var.get()
            if method == "browser":
                cookies_browser = browser_combo.get() if browser_combo else "chrome"
            elif method == "file":
                if cookie_path_entry:
                    cookie_file = cookie_path_entry.get().strip()
                    if not cookie_file or not os.path.exists(cookie_file):
                        messagebox.showerror("오류", "cookies.txt 파일을 찾을 수 없습니다.")
                        return
        elif cookie_var and cookie_var.get():
            cookies_browser = "chrome"

        options = {
            "save_path": save_path,
            "type": type_var.get(),
            "resolution": resolution,
            "subtitles": sub_var.get(),
            "cookies_browser": cookies_browser,
            "cookie_file": cookie_file,
        }

        self._add_download_task(url, options)
        url_entry.delete(0, "end")

    def _add_download_task(self, url, options, title="준비 중..."):
        item = DownloadItem(self.scroll_frame, url=url, title=title)
        if self.download_items:
            item.pack(fill="x", padx=6, pady=5, before=self.download_items[0])
        else:
            item.pack(fill="x", padx=6, pady=5)

        self.download_items.insert(0, item)
        item.set_save_path(options.get("save_path"))

        def on_complete(result):
            item.set_complete(result)
            self._record_history(url, options, result)

        task = self.download_manager.submit_download(
            url,
            options,
            progress_callback=lambda d: self.after(0, item.update_progress, d),
            completion_callback=lambda r: self.after(0, on_complete, r),
        )
        item.set_task(task)

    # --- Settings Modal ---
    def open_settings(self):
        toplevel = ctk.CTkToplevel(self)
        toplevel.title("설정")
        toplevel.geometry("460x580")
        toplevel.transient(self)
        toplevel.grab_set()
        toplevel.configure(fg_color=C_BG)

        # Default save path
        path_card = self._make_card(toplevel, "기본 저장 폴더")
        path_card.pack(fill="x", padx=16, pady=(16, 10))

        path_row = ctk.CTkFrame(path_card, fg_color="transparent")
        path_row.grid(row=1, column=0, padx=14, pady=(0, 12), sticky="ew")
        path_row.grid_columnconfigure(0, weight=1)

        default_path_entry = ctk.CTkEntry(path_row, height=34, font=ui_font(12))
        default_path_entry.insert(0, self.config_manager.get_default_save_path())
        default_path_entry.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        ctk.CTkButton(
            path_row,
            text="찾아보기",
            width=84,
            height=34,
            corner_radius=8,
            font=ui_font(12, "bold"),
            fg_color=C_ACCENT,
            hover_color=C_ACCENT_HOVER,
            command=lambda: self.browse_path(default_path_entry),
        ).grid(row=0, column=1)

        # Theme
        theme_card = self._make_card(toplevel, "화면 테마")
        theme_card.pack(fill="x", padx=16, pady=(0, 10))
        theme_var = ctk.StringVar(value=self.config_manager.get_appearance_mode())
        theme_menu = ctk.CTkOptionMenu(
            theme_card, values=["Dark", "Light", "System"], variable=theme_var, height=32, font=ui_font(12)
        )
        theme_menu.grid(row=1, column=0, padx=14, pady=(0, 12), sticky="w")

        # Modules
        mod_card = self._make_card(toplevel, "모듈 활성화 / 비활성화")
        mod_card.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        mod_card.grid_rowconfigure(1, weight=1)

        modules_frame = ctk.CTkScrollableFrame(mod_card, fg_color="transparent", height=170)
        modules_frame.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")

        self.module_vars = {}
        for mod_name, mod_label in [
            ("Video URL", "동영상 주소"),
            ("YouTube Channel", "채널 / 재생목록"),
            ("Udemy", "Udemy"),
            ("ScreenRecorder", "화면 녹화"),
        ]:
            var = ctk.BooleanVar(value=self.config_manager.get_module_status(mod_name))
            ctk.CTkCheckBox(modules_frame, text=mod_label, variable=var, font=ui_font(12)).pack(
                anchor="w", padx=6, pady=4
            )
            self.module_vars[mod_name] = var

        ctk.CTkButton(
            toplevel,
            text="저장 후 닫기",
            height=40,
            corner_radius=8,
            font=ui_font(13, "bold"),
            fg_color=C_PRIMARY,
            hover_color=C_PRIMARY_HOVER,
            command=lambda: self.save_settings(toplevel, default_path_entry.get().strip(), theme_var.get()),
        ).pack(fill="x", padx=16, pady=(4, 16))

    def save_settings(self, toplevel, default_save_path, appearance_mode):
        for mod, var in self.module_vars.items():
            self.config_manager.config["modules"][mod] = var.get()

        if default_save_path:
            self.config_manager.set_default_save_path(default_save_path)
            for entry in self.save_path_entries:
                try:
                    entry.delete(0, "end")
                    entry.insert(0, default_save_path)
                except Exception:
                    pass

        self.config_manager.set_appearance_mode(appearance_mode)
        ctk.set_appearance_mode(appearance_mode)
        self.config_manager.save_config()
        messagebox.showinfo("설정 저장", "설정이 저장되었습니다.\n모듈 변경 사항은 앱을 재시작하면 반영됩니다.")
        toplevel.destroy()


if __name__ == "__main__":
    try:
        if "--download-self-test" in sys.argv:
            from download_self_test import run

            sys.exit(run())
        if "--recorder-self-test" in sys.argv:
            from recorder_self_test import run

            sys.exit(run())
        app = App()

        def close_app():
            if app.screen_recorder.is_recording:
                app.screen_recorder.stop_recording()
                app.after(200, close_app)
            else:
                app.destroy()

        app.protocol("WM_DELETE_WINDOW", close_app)
        app.mainloop()
    except Exception:
        write_startup_log("Unhandled exception")
        with open(get_log_path(), "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
            f.write("\n")
        raise
