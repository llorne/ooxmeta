from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import sys


def get_config_dir() -> Path:
    """Return OS-standard user config directory (%APPDATA%\\ooxmeta on Windows)."""
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / "ooxmeta"
        return Path.home() / "AppData" / "Roaming" / "ooxmeta"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ooxmeta"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "ooxmeta"
    return Path.home() / ".config" / "ooxmeta"


def get_config_path() -> Path:
    return get_config_dir() / "config.json"


def get_resource_path(relative_path: str) -> Path:
    """Resolve bundled asset path for both PyInstaller builds and source runs."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path


def get_desktop_path() -> Path:
    """Return the user's Desktop path, accounting for Windows redirected folders."""
    if os.name == "nt":
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                desktop_raw, _ = winreg.QueryValueEx(key, "Desktop")
                expanded = Path(os.path.expandvars(desktop_raw))
                if expanded.exists():
                    return expanded
        except Exception:
            pass
    return Path.home() / "Desktop"


@dataclass
class AppConfig:
    language: str = "en"  # "en" | "ru"
    mode: str = "edit"  # "edit" | "strip"
    author: str = ""
    sync_last_modified_by: bool = True
    last_modified_by: str = ""

    # Date settings
    date_mode: str = "random"  # "random" | "manual"
    days_ago_min: int = 3
    days_ago_max: int = 4
    hour_start: int = 10
    hour_end: int = 23
    modified_near_now: bool = True
    manual_created: str = ""  # "YYYY-MM-DD HH:MM"
    manual_modified: str = ""  # "YYYY-MM-DD HH:MM"

    # Effort settings
    time_mode: str = "auto"  # "auto" | "manual"
    manual_minutes: int = 60
    manual_revisions: int = 8
    patch_word_rsids: bool = True
    normalize_app_tag: bool = True

    # Strip settings
    strip_reset_dates: bool = False

    # Output settings
    output_mode: str = "desktop"  # "desktop" | "alongside" | "custom" | "overwrite"
    custom_output_dir: str = ""
    sync_fs_timestamps: bool = True

    def save(self, path: Path | None = None) -> None:
        target = path or get_config_path()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        target = path or get_config_path()
        if not target.is_file():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return cls()
            valid_fields = set(cls.__dataclass_fields__)
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            return cls(**filtered)
        except Exception:
            return cls()
