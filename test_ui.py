"""화면을 띄우지 않고 새 UI가 엔진에 올바른 값을 넘기는지 확인한다."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if importlib.util.find_spec("pyaudiowpatch") is None:  # Windows 전용 라이브러리
    sys.modules["pyaudiowpatch"] = types.ModuleType("pyaudiowpatch")
if not hasattr(subprocess, "CREATE_NO_WINDOW"):
    subprocess.CREATE_NO_WINDOW = 0

from PySide6.QtCore import QEventLoop, QTimer

import config_manager
import look
import main


class UiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = main.create_application()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.notices = []
        for target, name, value in (
            (config_manager, "CONFIG_FILE", os.path.join(self.folder, "config.json")),
            (main, "get_history_path", lambda: os.path.join(self.folder, "history.jsonl")),
            (main, "get_download_log_path", lambda: os.path.join(self.folder, "download.log")),
            (main.App, "check_for_update_async", lambda *_a, **_k: None),
            (main.App, "notify", lambda _self, title, text: self.notices.append((title, text))),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.window = main.App()
        self.window._set_save_path(self.folder)
        self.calls = []

        def download(url, options, progress, cancel_event=None):
            self.calls.append((url, options, threading.current_thread()))
            progress({"status": "downloading", "_percent_str": " 50.0%", "info_dict": {"title": "제목"}})
            return {"success": "bad" not in url, "error": "실패", "info": {"title": "제목"}}

        self.window.download_manager.downloader.download = download

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.application.processEvents()

    def page(self, key):
        return self.window.pages[key].widget()

    def wait(self, condition):
        for _ in range(250):
            if condition():
                return
            # QTest.qWait 는 다른 스레드를 멈춰 세우므로 앱과 같은 이벤트 루프로 기다린다
            loop = QEventLoop()
            QTimer.singleShot(20, loop.quit)
            loop.exec()
        self.fail("5초 안에 끝나지 않았습니다.")

    def test_download_options_and_completion(self):
        page = self.page("Video URL")
        page.url.setText("https://example.com/a")
        page.kind._pick("audio")
        page.resolution.set_value("1080")
        page.subtitles.setChecked(True)
        page.auth._pick("browser")
        page.browser.set_value("whale")
        page.go.click()
        item = self.window.download_items[0]
        self.wait(lambda: item.is_finished)
        url, options, thread = self.calls[0]
        self.assertEqual(url, "https://example.com/a")
        self.assertEqual(
            options,
            {"save_path": self.folder, "type": "audio", "resolution": "1080", "subtitles": True,
             "cookies_browser": "whale", "cookie_file": None},
        )
        self.assertIsNot(thread, threading.main_thread())
        self.assertEqual(item.title_label.full, "제목")
        self.assertEqual(page.url.text(), "")
        self.window.clear_completed_items()
        self.assertEqual(self.window.download_items, [])

    def test_failed_download_can_be_retried(self):
        self.window._add_download_task("https://example.com/bad", {"save_path": self.folder})
        self.wait(lambda: self.window.download_items[0].is_finished)
        self.window.retry_failed_downloads()
        self.wait(lambda: len(self.calls) == 2 and self.window.download_items[0].is_finished)

    def test_error_shows_the_original_cause(self):
        item = main.DownloadItem("https://example.com")
        item.set_complete({"success": False, "error": "안내문\n\n(Original: \x1b[0;31mERROR:\x1b[0m [123av] 원인\n둘째 줄)"})
        self.assertEqual(item.status_label.text(), "오류: ERROR: [123av] 원인")

    def test_invalid_input_is_reported(self):
        page = self.page("Video URL")
        page.go.click()
        page.url.setText("https://example.com/a")
        page.auth._pick("file")
        page.go.click()
        channel = self.page("YouTube Channel")
        channel.url.setText("https://youtube.com/@a")
        channel.count.setText("0")
        channel.go.click()
        self.assertEqual(len(self.notices), 3)
        self.assertEqual(self.calls, [])

    def test_channel_range(self):
        page = self.page("YouTube Channel")
        page.url.setText("https://youtube.com/@a")
        page.start.setText("3")
        page.count.setText("2")
        with patch("core.DownloaderCore.get_channel_videos", return_value=[{"id": "x", "title": "X"}, {"url": "https://y"}]) as get:
            page.go.click()
            self.wait(lambda: len(self.calls) == 2)
        self.assertEqual((get.call_args.kwargs["start"], get.call_args.kwargs["end"]), (3, 4))

    def test_tabs_can_be_hidden_but_not_all(self):
        for switch in self.window.module_switches.values():
            switch.setChecked(False)
        self.assertEqual(list(self.window.tabs.buttons), ["ScreenRecorder"])
        self.assertTrue(self.window.module_switches["ScreenRecorder"].isChecked())
        self.assertEqual(len(self.notices), 1)

    def test_settings_returns_to_same_tab(self):
        self.window.select_module("ScreenRecorder")
        self.window.toggle_settings()
        self.assertIsNone(self.window.tabs.value())
        self.window.tabs.buttons["ScreenRecorder"].click()
        self.assertEqual(self.window.views.currentIndex(), 0)
        self.assertEqual(self.window.tabs.value(), "ScreenRecorder")

    def test_sky_choice_is_saved_and_old_theme_is_kept(self):
        self.window.choose_sky("dusk")
        self.assertEqual(config_manager.ConfigManager().get_sky(), "dusk")
        config = config_manager.ConfigManager()
        del config.config["general"]["sky"]
        config.config["general"]["appearance_mode"] = "Dark"
        self.assertEqual(config.get_sky(), "night")
        self.assertTrue(look.is_dark("auto", 23))
        self.assertFalse(look.is_dark("auto", 12))

    def test_close_waits_for_recording(self):
        recorder = self.window.screen_recorder
        recorder.is_recording = True
        with patch.object(recorder, "stop_recording") as stop:
            self.window.show()
            self.assertFalse(self.window.close())
            stop.assert_called()
            recorder.is_recording = False
            self.wait(lambda: not self.window.isVisible())

    def test_recording_command_matches_ffmpeg_version(self):
        for returncode, expected in ((0, 2), (1, 0)):
            recorder = main.ScreenRecorder("ffmpeg")
            with patch("screen_recorder.subprocess.run") as run:
                run.return_value.returncode = returncode
                command = recorder._build_recording_command("out.mp4", audio_device="마이크")
            self.assertEqual(command.count("-thread_queue_size"), expected)
            self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
