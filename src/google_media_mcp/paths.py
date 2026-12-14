"""Resolve on the MCP host, independently of the worker's temporary directory."""

import io
import os
import re
import tempfile
import uuid
from pathlib import Path

from PIL import Image

from . import config

IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


def local_path(value: str, default: Path) -> Path:
    if (
        not value.strip()
        or value.endswith("/")
        or "\\" in value
        or any(ord(c) < 32 for c in value)
        or value.split("/")[-1] in (".", "..")
    ):
        raise ValueError("请指定文件名或含文件名的本机绝对路径。")
    if "/" not in value:
        return default / value
    path = Path(value).expanduser() if value.startswith("~/") else Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("仅支持文件名、~/ 开头的路径或绝对路径。")
    return path


def reference_path(value: str) -> Path:
    src = local_path(value, config.INPUT)
    if "/" not in value and not os.path.lexists(src):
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
        if len(os.fsencode(path.name)) > os.pathconf(path.parent, "PC_NAME_MAX"):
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
    try:
        with target.open("xb") as stream:
            try:
                stream.write(data)
                stream.flush()
            except OSError:
                target.unlink(missing_ok=True)
                raise
    except FileExistsError as exc:
        raise ValueError("目标文件已存在，未覆盖。") from exc
    return str(target)
