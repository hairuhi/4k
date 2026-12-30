import copy
import json
import os
from app_paths import get_config_path, get_default_download_dir

CONFIG_FILE = get_config_path()

DEFAULT_CONFIG = {
    "modules": {
        "Video URL": True,
        "YouTube Channel": True,
        "Udemy": False,
        "ScreenRecorder": True,
    },
    "screen_recorder": {
        "audio_enabled": True,
        "frame_rate": 30,
        "audio_device": "",
    },
    "general": {
        "default_save_path": "",
        "appearance_mode": "Light",
        "sky_ui_defaults_v2_1": True,
    },
}


class ConfigManager:
    def __init__(self):
        self.config = self.load_config()

    def load_config(self):
        if not os.path.exists(CONFIG_FILE):
            return copy.deepcopy(DEFAULT_CONFIG)

        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved_config = json.load(f)
                config = copy.deepcopy(DEFAULT_CONFIG)
                for key, value in saved_config.items():
                    if key == "modules" and isinstance(value, dict):
                        for mod_key, mod_val in value.items():
                            if mod_key in config["modules"]:
                                config["modules"][mod_key] = bool(mod_val)
                    elif key in config and isinstance(value, dict):
                        config[key].update(value)
                    else:
                        config[key] = value
                if not saved_config.get("general", {}).get("sky_ui_defaults_v2_1"):
                    config["modules"]["Udemy"] = False
                    config.setdefault("general", {})["appearance_mode"] = "Light"
                    config["general"]["sky_ui_defaults_v2_1"] = True
                return config
        except Exception as e:
            print(f"Error loading config: {e}")
            return copy.deepcopy(DEFAULT_CONFIG)

    def save_config(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving config: {e}")

    def get_module_status(self, module_name):
        return self.config["modules"].get(module_name, True)

    def set_module_status(self, module_name, enabled):
        self.config["modules"][module_name] = enabled
        self.save_config()

    def get_screen_recorder_config(self):
        return self.config.setdefault(
            "screen_recorder", copy.deepcopy(DEFAULT_CONFIG["screen_recorder"])
        )

    def get_default_save_path(self):
        saved = self.config.get("general", {}).get("default_save_path", "")
        return saved if saved else get_default_download_dir()

    def set_default_save_path(self, path):
        self.config.setdefault("general", {})["default_save_path"] = path
        self.save_config()

    def get_sky(self):
        """창 바탕 하늘. 고른 적이 없으면 예전 밝기 설정(Light/Dark/System)을 이어받는다."""
        general = self.config.get("general", {})
        sky = general.get("sky")
        if sky in ("auto", "dawn", "day", "dusk", "night"):
            return sky
        return {"Dark": "night", "System": "auto"}.get(general.get("appearance_mode"), "day")

    def set_sky(self, sky):
        self.config.setdefault("general", {})["sky"] = sky
        self.save_config()
