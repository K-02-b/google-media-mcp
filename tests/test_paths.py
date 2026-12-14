import asyncio
import io
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from google_media_mcp import config, paths, server


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(config, "INPUT", tmp_path / "in")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "out")
    config.INPUT.mkdir()
    config.OUTPUT.mkdir()


def test_reference_search_order(tmp_path):
    name = "参考 图.jpg"
    prev = config.OUTPUT / name
    prev.touch()
    assert paths.reference_path(name) == prev
    original = config.INPUT / name
    original.touch()
    assert paths.reference_path(name) == original
    assert paths.reference_path(str(prev)) == prev
    assert paths.reference_path("~/out/" + name) == prev


@pytest.mark.parametrize(
    "name",
    [
        "a/b.png",
        "../outside.png",
        "~/../escape.jpg",
        "https://example.org/test.png",
        "photo",
        "x.wav",
        "",
    ],
)
def test_invalid_output(name):
    with pytest.raises(ValueError):
        paths.destination(name, "image")


@pytest.mark.parametrize(
    ("suffix", "actual"), [("PNG", "PNG"), ("jpg", "JPEG"), ("jpeg", "JPEG"), ("webp", "WEBP")]
)
def test_export(suffix, actual, tmp_path):
    buf = io.BytesIO()
    Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(buf, format="PNG")
    path = tmp_path / "新目录" / f"图片 1.{suffix}"
    assert paths.save(buf.getvalue(), "png", output_path=str(path)) == str(path)
    with Image.open(path) as im:
        assert im.format == actual
        if actual == "JPEG":
            assert im.getpixel((0, 0)) == (255, 255, 255)


def test_protect_existing_file_and_link(tmp_path):
    existing = config.OUTPUT / "test.wav"
    existing.write_bytes(b"original")
    link = tmp_path / "x.wav"
    cases = ["test.wav"]
    try:
        link.symlink_to(tmp_path / "broken")
        cases.append(str(link))
    except OSError:
        if os.name != "nt":
            raise
    for path in cases:
        with pytest.raises(ValueError, match="未覆盖"):
            paths.save(b"new", "wav", output_path=path)
    assert existing.read_bytes() == b"original"


@pytest.mark.skipif(os.name != "nt", reason="Windows drive and device syntax")
def test_windows_path_spelling(tmp_path):
    expected = tmp_path / "中文 目录" / "文件.png"
    assert paths.local_path(str(expected), tmp_path) == expected
    assert paths.local_path(expected.as_posix(), tmp_path) == expected
    assert paths.local_path(r"~\中文 目录\文件.png", tmp_path) == expected
    for invalid in (
        r"C:file.png",
        r"\file.png",
        r"\\?\C:\file.png",
        r"NUL.png",
        r"file.png:stream",
        r"a\b.png",
    ):
        with pytest.raises(ValueError):
            paths.local_path(invalid, tmp_path)


def test_aliases_pass_full_paths(monkeypatch, tmp_path):
    submit = AsyncMock(return_value={})
    monkeypatch.setattr(server, "submit", submit)
    (config.INPUT / "参考.png").touch()
    asyncio.run(
        server.generate_image("海报", "cover", ImagePaths=["参考.png"], OutputPath="封面.png")
    )
    assert submit.call_args.kwargs["reference_images"] == [str(config.INPUT / "参考.png")]
    assert submit.call_args.kwargs["output_path"] == str(config.OUTPUT / "封面.png")
    asyncio.run(server.google_tts_charon("hello", output_path="~/自定义/旁白.wav"))
    assert Path(submit.call_args.kwargs["output_path"]) == tmp_path / "自定义" / "旁白.wav"
