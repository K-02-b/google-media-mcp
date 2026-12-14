"""Read process configuration. Keep mutable data outside the Python installation."""

import os
import shutil
from pathlib import Path

from .platform_io import WINDOWS

HOME = Path.home()
LOCAL_DATA = Path(os.getenv("LOCALAPPDATA") or HOME / "AppData/Local")
ROAMING_DATA = Path(os.getenv("APPDATA") or HOME / "AppData/Roaming")


def absolute_path(variable: str, default: Path) -> Path:
    path = Path(os.getenv(variable) or default).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{variable} 必须是绝对路径")
    return path


BASE = absolute_path(
    "GMM_DATA_DIR", (LOCAL_DATA if WINDOWS else HOME / ".local/share") / "google-media-mcp"
)
CONFIG = absolute_path(
    "GMM_CONFIG_DIR", (ROAMING_DATA if WINDOWS else HOME / ".config") / "codex-google-media"
)
JOBS = BASE / "jobs"
INPUT = absolute_path("GMM_INPUT_DIR", BASE / "input")
OUTPUT = absolute_path("GMM_OUTPUT_DIR", BASE / "output")
ALLOW_PAID_FALLBACK = os.getenv("GMM_ALLOW_PAID_FALLBACK") == "true"
KEY = CONFIG / "free-tts.key"
FAL_KEY = CONFIG / "fal-tts.key"
PROXY = os.getenv("GMM_PROXY") or None
AGY_NAME = "agy.exe" if WINDOWS else "agy"
AGY = absolute_path(
    "GMM_AGY_PATH",
    Path(
        shutil.which(AGY_NAME)
        or (LOCAL_DATA / "agy/bin" if WINDOWS else HOME / ".local/bin") / AGY_NAME
    ),
)
AGY_HOME = HOME / ".gemini/antigravity-cli"
AGY_MODEL = os.getenv("GMM_AGY_MODEL") or "gemini-4-hydrogen-low"
TTS = "gemini-3.8-flash-tts"
FAL_URL = "https://fal.run/google/gemini-3.8-flash-tts"


def initialize() -> None:
    if not WINDOWS:
        os.umask(0o077)
    JOBS.mkdir(mode=0o700, parents=True, exist_ok=True)
    INPUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    OUTPUT.mkdir(mode=0o700, parents=True, exist_ok=True)


def configured(path: Path) -> bool:
    try:
        st = path.lstat()
        return (
            not path.is_symlink()
            and path.is_file()
            and (WINDOWS or (st.st_uid == os.getuid() and not st.st_mode & 0o077))
            and 0 < st.st_size <= 4096
        )
    except OSError:
        return False


def upstream_directory() -> Path:
    fallback = LOCAL_DATA if WINDOWS else HOME / ".local/share"
    return (
        Path(os.environ.get("XDG_DATA_HOME") or fallback)
        / "codex-google-media/nb3-pixel-character-craft"
    )
