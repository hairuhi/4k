import os
import platform
import sys

# 설정·기록 폴더 이름. 앱 이름은 하늘담기로 바뀌었지만, 쓰던 설정이 이어지도록 그대로 둔다.
APP_NAME = "Py4KDownloaderWindows"


def _ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_data_dir() -> str:
    system = platform.system().lower()
    if system == "darwin":
        return _ensure_dir(os.path.expanduser(f"~/Library/Application Support/{APP_NAME}"))
    if system == "windows":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return _ensure_dir(os.path.join(base, APP_NAME))
    return _ensure_dir(os.path.expanduser(f"~/.local/share/{APP_NAME}"))


def get_config_path() -> str:
    return os.path.join(get_data_dir(), "config.json")


def get_default_download_dir() -> str:
    return _ensure_dir(os.path.expanduser(f"~/Downloads/{APP_NAME}"))


def get_log_path() -> str:
    return os.path.join(get_data_dir(), "app_startup.log")


def get_history_path() -> str:
    return os.path.join(get_data_dir(), "download_history.jsonl")


def get_download_log_path() -> str:
    return os.path.join(get_data_dir(), "download.log")
