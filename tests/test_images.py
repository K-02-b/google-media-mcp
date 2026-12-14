import json
import os
import uuid
from unittest.mock import Mock

import pytest
from PIL import Image

from google_media_mcp import config, images


def test_two_references(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE", tmp_path)
    monkeypatch.setattr(config, "INPUT", tmp_path)
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "output")
    monkeypatch.setattr(images, "AGY_HOME", tmp_path)
    monkeypatch.setattr(images, "quotas", lambda: {"5h": 0.9, "week": 1})
    refs = []
    for i in range(2):
        file = tmp_path / f"test{i}.jpg"
        Image.new("RGB", (120, 120)).save(file)
        refs.append(str(file))

    def agy(*args, workspace, **kwargs):
        prompt = args[-1]
        assert "16:9" in prompt and "whale_daisy" in prompt
        processed = [str(workspace / f"reference_{j}.png") for j in (1, 2)]
        assert json.dumps(processed) in prompt
        folder = tmp_path / "brain" / str(uuid.uuid4())
        logs = folder / ".system_generated/logs"
        logs.mkdir(parents=True)
        call = {"name": "generate_image", "args": {"ImagePaths": json.dumps(processed)}}
        (logs / "transcript.jsonl").write_text(json.dumps({"tool_calls": [call]}))
        Image.new("RGB", (160, 90)).save(folder / "demo.jpg")
        return {"conversation_id": folder.name}

    monkeypatch.setattr(images, "run_agy", agy)
    result = images.image(
        "纸雕", ["test0.jpg", refs[1]], "16:9", "whale_daisy", tmp_path, "合成 图.png"
    )
    assert result["path"] == str(config.OUTPUT / "合成 图.png")
    with Image.open(result["path"]) as im:
        assert im.format == "PNG"
    assert result["reference_count"] == 2 and result["references_verified"]
    assert result["aspect_ratio_matched"] and result["width"] == 160


def test_quota_exhausted(tmp_path, monkeypatch):
    monkeypatch.setattr(images, "quotas", lambda: {"5h": 0, "week": 1})
    monkeypatch.setattr(images, "run_agy", Mock(side_effect=AssertionError("unexpected request")))
    with pytest.raises(ValueError, match="额度"):
        images.image("test", [], "1:1", None, tmp_path)


def test_reject_unsafe_reference(tmp_path):
    file = tmp_path / "foo.jpg"
    file.write_bytes(b"invalid")
    link = tmp_path / "link.jpg"
    cases = [[str(file)], ["relative.jpg"], ["a"] * 4]
    try:
        link.symlink_to(file)
        cases.append([str(link)])
    except OSError:
        if os.name != "nt":
            raise
    for paths in cases:
        with pytest.raises(ValueError):
            images.stage_references(paths, tmp_path)
