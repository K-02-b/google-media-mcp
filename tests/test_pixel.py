import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageOps

from google_media_mcp import pixel


@pytest.fixture(scope="module")
def upstream():
    path = os.environ.get("GMM_TEST_PIXEL_UPSTREAM")
    if not path:
        pytest.skip("set GMM_TEST_PIXEL_UPSTREAM to run pinned-upstream integration")
    return Path(path)


def cli(*args, code=0):
    proc = subprocess.run(
        [sys.executable, "-m", "google_media_mcp", "pixel", *map(str, args)],
        capture_output=True,
        text=True,
        timeout=35,
    )
    assert proc.returncode == code, proc.stderr or proc.stdout
    return json.loads(proc.stdout) if code in (0, 3) else proc.stderr


@pytest.mark.parametrize(
    ("perspective", "sources", "mirrors", "pilot"),
    [
        ("iso8", ["S", "SE", "E", "NE", "N"], {"NW": "NE", "W": "E", "SW": "SE"}, "SE"),
        ("topdown4", ["S", "E", "N"], {"W": "E"}, "S"),
    ],
)
def test_full_cycle(upstream, tmp_path, perspective, sources, mirrors, pilot):
    ref1 = tmp_path / "original-character.png"
    Image.new("RGB", (64, 64), "green").save(ref1)
    base = (
        "--upstream",
        upstream,
        "--project",
        tmp_path / "project",
        "--perspective",
        perspective,
    )
    assert "尚未提取" in cli("assemble", *base, code=2)
    for direction in [pilot, *(d for d in sources if d != pilot)]:
        options = (*base, "--direction", direction)
        plan = cli("plan", *options, "--ref1", ref1)
        assert plan["reference_images"][0] == str(ref1)
        assert plan["aspect_ratio"] == "4:3"
        assert f"ref2_walk_{direction}_2x4.png" in plan["reference_images"][1]
        assert plan["output_path"].endswith(f"incoming/{direction}_2x4.png")
        if direction == "N":
            assert "no eyes or face" in plan["prompt"]
        # Use the pinned CC0 pose card as an ideal synthetic raw, not a claim of cloud generation.
        raw = Path(plan["reference_images"][1])
        task_file = tmp_path / "result.json"
        task_file.write_text(
            json.dumps(
                {
                    "status": "succeeded",
                    "result": {
                        "path": str(raw),
                        "width": 2160,
                        "height": 1620,
                        "aspect_ratio_matched": True,
                        "reference_count": 2,
                        "references_verified": True,
                    },
                }
            )
        )
        receipt = cli("import", *options, "--result", task_file)
        assert receipt["referenceVerification"]["referencesVerified"] is True
        assert Path(receipt["raw"]).read_bytes() == raw.read_bytes()
        assert cli("import", *options) == receipt
        assert "勿重复生成" in cli("plan", *options, "--ref1", ref1, code=2)
        qc = cli("extract", *options)
        assert qc["input"]["scale"] == [12, 12]
        assert qc["technicalPass"] and len(qc["frames"]) == 8
    report = cli("assemble", *base)
    assert report["rows"] == sources + list(mirrors)
    assert report["technicalPass"] and report["qc"]["totalEmptyFrames"] == 0
    assert report["footPivot"] == [32, 58]
    with Image.open(report["output"]) as sheet:
        assert sheet.size == (512, len(report["rows"]) * 64)
        for mirrored, source in mirrors.items():
            src = report["rows"].index(source) * 64
            dst = report["rows"].index(mirrored) * 64
            for x in range(0, 512, 64):
                a = sheet.crop((x, src, x + 64, src + 64))
                b = sheet.crop((x, dst, x + 64, dst + 64))
                assert (
                    ImageChops.difference(ImageOps.mirror(a), b).getbbox(alpha_only=False) is None
                )


def test_scale_and_aspect(tmp_path):
    path = tmp_path / "image.png"
    Image.new("RGB", (1024, 768), "red").save(path)
    with pytest.raises(ValueError, match="低于 10×"):
        pixel.raw_geometry(path, False)
    assert not pixel.raw_geometry(path, True)["meetsMinimumScale"]
    Image.new("RGB", (1920, 1080), "red").save(path)
    with pytest.raises(ValueError, match="4:3"):
        pixel.raw_geometry(path, True)


def test_result_must_verify_references(tmp_path):
    path = tmp_path / "result.json"
    path.write_text(json.dumps({"path": "/tmp/test.png", "reference_count": 2}))
    with pytest.raises(ValueError, match="没有验证有序双参考图"):
        pixel.read_result(path)


def test_low_scale_stays_failed_and_raw_is_preserved(upstream, tmp_path):
    raw = tmp_path / "low.png"
    card = upstream / "mannequins/studio_64/topdown4/cards/ref2_walk_S_2x4.png"
    with Image.open(card) as im:
        im.resize((1024, 768), Image.Resampling.NEAREST).save(raw)
    options = (
        "--upstream",
        upstream,
        "--project",
        tmp_path / "project",
        "--perspective",
        "topdown4",
        "--direction",
        "S",
    )
    assert "低于 10×" in cli("import", *options, "--raw", raw, code=2)
    receipt = cli("import", *options, "--raw", raw, "--allow-low-scale")
    assert receipt["referenceVerification"]["referencesVerified"] is None
    report = cli("extract", *options, "--allow-low-scale", code=3)
    assert "belowMinimumScale" in report["qualityFlags"]
    assert Path(report["out"]).exists()
    copy = Path(receipt["raw"])
    assert copy.read_bytes() == raw.read_bytes()
    copy.write_bytes(card.read_bytes())
    assert "导入记录不一致" in cli("extract", *options, code=2)


@pytest.mark.parametrize(
    ("arch", "cell", "grid", "actual", "scale"),
    [
        ("chibi_32", 32, (104, 78), (1152, 864), 1152 / 104),
        ("cozy_48", 48, (140, 105), (2100, 1575), 15),
    ],
)
def test_alternative_archetype_from_unpacked_directory(
    upstream, tmp_path, arch, cell, grid, actual, scale
):
    unpacked = tmp_path / "unpacked"
    unpacked.mkdir()
    shutil.copyfile(upstream / "LICENSE", unpacked / "LICENSE")
    for path in ["tools", f"mannequins/{arch}"]:
        shutil.copytree(upstream / path, unpacked / path)
    assert not (unpacked / ".git").exists()
    ref1 = tmp_path / "character.png"
    Image.new("RGB", (64, 64), "green").save(ref1)
    raw = tmp_path / "raw.png"
    base = (
        "--upstream",
        unpacked,
        "--project",
        tmp_path / "project",
        "--perspective",
        "topdown4",
        "--cycle",
        "idle",
        "--archetype",
        arch,
        "--direction",
        "S",
    )
    plan = cli("plan", *base, "--ref1", ref1)
    assert f"{grid[0]}×{grid[1]}" in plan["prompt"]
    card = Path(plan["reference_images"][1])
    with Image.open(card) as image:
        image.resize(actual, Image.Resampling.NEAREST).save(raw)
    assert cli("import", *base, "--raw", raw)["input"]["scale"] == [scale, scale]
    qc = cli("extract", *base)
    assert qc["technicalPass"]
    with Image.open(qc["out"]) as strip:
        assert strip.size == (8 * cell, cell)
    with card.open("ab") as stream:
        stream.write(b"modified")
    assert "姿势卡与固定版本" in cli("extract", *base, code=2)


def test_changed_upstream_tool_is_not_executed(tmp_path, upstream):
    tools = tmp_path / "upstream/tools"
    tools.mkdir(parents=True)
    tool = tools / "extract_nb3_strip.py"
    shutil.copyfile(upstream / "tools" / tool.name, tool)
    with tool.open("ab") as stream:
        stream.write(b"\nraise RuntimeError('modified')\n")
    with pytest.raises(ValueError, match="上游文件与固定版本不一致"):
        pixel.run_upstream(tools.parent, tmp_path, tool.name)
