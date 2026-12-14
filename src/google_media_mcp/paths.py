"""Resolve on the MCP host, independently of the worker's temporary directory."""

import io
import os
import re
import tempfile
import uuid
from pathlib import Path

from PIL import Image

from . import config
from .platform_io import WINDOWS

IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


def bare_name(value: str) -> bool:
    return "/" not in value and "\\" not in value and not Path(value).drive


def local_path(value: str, default: Path) -> Path:
    path = Path(value)
    if (
        not value.strip()
        or value.endswith(("/", "\\"))
        or (not WINDOWS and "\\" in value)
        or any(ord(c) < 32 for c in value)
        or re.split(r"[/\\]", value)[-1] in (".", "..")
        or (WINDOWS and value.replace("/", "\\").startswith(("\\\\?\\", "\\\\.\\")))
    ):
        raise ValueError("请指定文件名或含文件名的本机绝对路径。")
    if WINDOWS and any(
        part.endswith((" ", "."))
        or re.search(r'[<>:"|?*]', part)
        or re.match(
            r"(?i)^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)(?:\.|$)",
            part.split(".")[0].rstrip(),
        )
        for part in path.parts
        if part != path.anchor
    ):
        raise ValueError("路径包含 Windows 保留名称或字符。")
    if bare_name(value):
        return default / value
    if value.startswith(("~/", "~\\")):
        path = path.expanduser()
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("仅支持文件名、~/ 开头的路径或绝对路径。")
    return path


def reference_path(value: str) -> Path:
    src = local_path(value, config.INPUT)
    if bare_name(value) and not os.path.lexists(src):
        src = config.OUTPUT / value
    if src.is_symlink() or not src.is_file():
        raise ValueError(f"未找到可用参考图 {value}，请核对输入目录或使用完整文件路径。")
    return src


def destination(value: str | None, kind: str, *, check_available: bool = True) -> Path | None:
    if value is None:
        return None
    path = local_path(value, config.OUTPUT)
    allowed = IMAGE_FORMATS if kind == "image" else {".wav": "WAV"}
    if path.suffix.lower() not in allowed:
        raise ValueError("输出文件需要包含扩展名，可用 " + "、".join(allowed))
    if not check_available:
        return path
    if os.path.lexists(path):
        raise ValueError(f"目标已存在，未覆盖，请另选文件名。{path}")
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        name_max = 255 if WINDOWS else os.pathconf(path.parent, "PC_NAME_MAX")
        name_length = (
            len(path.name.encode("utf-16-le")) // 2 if WINDOWS else len(os.fsencode(path.name))
        )
        if name_max > 0 and name_length > name_max:
            raise ValueError("文件名过长，请缩短后再试。")
        with tempfile.TemporaryFile(dir=path.parent):
            pass
    except OSError as exc:
        raise ValueError(f"输出目录无法写入 {path.parent}") from exc
    return path


def convert_image(data: bytes, target: str) -> bytes:
    with Image.open(io.BytesIO(data)) as im, io.BytesIO() as buf:
        if target == "JPEG" and im.has_transparency_data:
            rgba = im.convert("RGBA")
            canvas = Image.new("RGB", im.size, "white")
            canvas.paste(rgba, mask=rgba.getchannel("A"))
            canvas.save(buf, format="JPEG", quality=95)
        else:
            im.convert("RGBA" if im.has_transparency_data else "RGB").save(
                buf, format=target, quality=95
            )
        return buf.getvalue()


def save(data: bytes, ext: str, name: str | None = None, output_path: str | None = None) -> str:
    if name and not re.fullmatch(r"[a-z0-9_]{1,90}", name):
        raise ValueError("输出文件名格式错误。")
    target = destination(output_path, "tts" if ext == "wav" else "image")
    if target is None:
        config.OUTPUT.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = config.OUTPUT / f"{name + '_' if name else ''}{uuid.uuid4().hex}.{ext}"
    elif ext != "wav" and IMAGE_FORMATS[target.suffix.lower()] != IMAGE_FORMATS["." + ext]:
        data = convert_image(data, IMAGE_FORMATS[target.suffix.lower()])
    created = False
    try:
        with target.open("xb") as stream:
            created = True
            stream.write(data)
            stream.flush()
    except FileExistsError as exc:
        raise ValueError("目标文件已存在，未覆盖。") from exc
    except OSError:
        if created:
            target.unlink(missing_ok=True)
        raise
    return str(target)
