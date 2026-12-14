import json
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageOps
from test_pixel import cli
from test_pixel import isolated_job_storage as isolated_job_storage
from test_pixel import upstream as upstream

from google_media_mcp import pixel, pixel_frames


def options(path, perspective="topdown4", arch="chibi_32"):
    return ("--project", path / "project", "--archetype", arch, "--perspective", perspective)


def test_export_legacy_sheet_and_preserve_failed_qc(tmp_path):
    out = tmp_path / "project/cozy_48/iso8/walk/out"
    out.mkdir(parents=True)
    rows = list(pixel_frames.rows_for("iso8"))
    sheet = Image.new("RGBA", (384, 384))
    sheet.putpixel((48, rows.index("SW") * 48), (12, 34, 56, 255))
    sheet.save(out / "walk.png")
    pixel.write_json(
        out / "walk.meta.json",
        {
            "rows": rows,
            "cols": 8,
            "cellSize": [48, 48],
            "footPivot": [24, 40],
            "recommendedFps": 9,
            "cycle": "walk",
            "perspective": "iso8",
            "archetype": "cozy_48",
            "sheetSize": [384, 384],
            "technicalPass": False,
            "qc": {"pass": True},
        },
    )
    base = (*options(tmp_path, "iso8", "cozy_48"), "--direction", "SW", "--frame", 2)
    for flags, size in [(("--size", 512), 512), (("--size", 1024), 1024), (("--scale", 3), 144)]:
        report = cli("export", *base, *flags, code=3)
        assert report["frameSize"] == [size, size] and report["addsDetail"] is False
        assert report["fps"] == 9 and report["footPivot"] == [size // 2, round(size * 40 / 48)]
        root = Path(report["output"])
        assert json.loads((root / "manifest.json").read_text(encoding="utf-8")) == report
        assert report["frames"] == [
            {"direction": "SW", "frame": 2, "path": "SW/02.png", "mirroredFrom": "SE"}
        ]
        with Image.open(root / "SW/02.png") as frame:
            assert frame.size == (size, size) and frame.mode == "RGBA"
            expected = sheet.crop((48, 336, 96, 384)).resize(frame.size, Image.Resampling.NEAREST)
            assert ImageChops.difference(frame, expected).getbbox(alpha_only=False) is None
        assert "已存在" in cli("export", *base, *flags, code=2)


@pytest.mark.usefixtures("upstream")
def test_hd_plan_order_and_exact_crop(request, tmp_path, monkeypatch):
    upstream_dir = request.getfixturevalue("upstream")
    inputs = tmp_path / "input"
    inputs.mkdir()
    monkeypatch.setenv("GMM_INPUT_DIR", str(inputs))
    ref = inputs / "character.png"
    Image.new("RGB", (128, 128), "blue").save(ref)
    settings = (*options(tmp_path, "iso8", "studio_64"), "--upstream", upstream_dir)
    for frame_num, top, height in [(1, 0, 804), (5, 804, 816)]:
        cmd = (*settings, "--direction", "SE", "--frame", frame_num, "--ref1", ref.name)
        plan = cli("hd-plan", *cmd)
        assert plan == cli("hd-plan", *cmd)
        assert plan["aspect_ratio"] == "1:1" and f"pose {frame_num}" in plan["prompt"]
        assert plan["reference_images"][0] == str(ref)
        assert Path(plan["output_path"]).as_posix().endswith(f"incoming/SE_{frame_num:02}.png")
        with (
            Image.open(plan["reference_images"][1]) as pose,
            Image.open(
                upstream_dir / "mannequins/studio_64/iso8/cards/ref2_walk_SE_2x4.png"
            ) as card,
        ):
            assert pose.size == (height, height)
            left = (height - 540) // 2
            assert pose.getpixel((0, 0)) == pixel_frames.MAGENTA
            diff = ImageChops.difference(
                pose.crop((left, 0, left + 540, height)), card.crop((0, top, 540, top + height))
            )
            assert diff.getbbox() is None


def make_raw(path, size, n=0):
    image = Image.new("RGB", (size, size), pixel_frames.MAGENTA)
    draw = ImageDraw.Draw(image)
    draw.rectangle((size // 4, size // 5, size // 2 + n, size * 3 // 4), fill="red")
    draw.rectangle((size // 2, size // 3, size * 3 // 4, size // 2), fill="green")
    image.save(path)


def test_hd_import_render_two_sizes_and_no_overwrite(tmp_path, monkeypatch):
    base = (*options(tmp_path), "--direction", "S", "--frame", 1)
    output = tmp_path / "default-output"
    output.mkdir()
    monkeypatch.setenv("GMM_OUTPUT_DIR", str(output))
    raw = output / "generated.png"
    make_raw(raw, 768)
    task = tmp_path / "result.json"
    result = {
        "path": str(raw),
        "reference_count": 2,
        "references_verified": False,
        "aspect_ratio_matched": True,
        "width": 768,
        "height": 768,
    }
    pixel.write_json(task, {"status": "succeeded", "result": result})
    assert "没有验证" in cli("hd-import", *base, "--result", task, code=2)
    result["references_verified"] = True
    pixel.write_json(task, {"status": "succeeded", "result": result})
    assert "缺少本机 task_id" in cli("hd-import", *base, "--result", task, code=2)
    receipt = cli("hd-import", *base, "--raw", raw.name)
    assert receipt["referencesVerified"] is None and receipt["rawSha256"] == pixel.digest(raw)
    assert cli("hd-import", *base) == receipt
    assert cli("hd-import", *base, "--raw", raw.name) == receipt
    for size, code in [(512, 0), (1024, 3)]:
        args = (*base, "--size", size)
        rendered = cli("hd-render", *args, code=code)
        assert cli("hd-render", *args, code=code) == rendered
        assert rendered["source"]["rawSha256"] == receipt["rawSha256"]
        assert rendered["nativeResolutionMet"] == (size == 512)
        assert rendered["foregroundScale"] <= 1
        with Image.open(rendered["output"]) as frame:
            bounds = frame.getchannel("A").getbbox()
            assert frame.size == (size, size) and frame.mode == "RGBA"
            assert bounds[3] == rendered["footPivot"][1] == round(size * 27 / 32)
            assert frame.getpixel((0, 0))[3] == 0
            assert abs((bounds[2] - bounds[0]) / (bounds[3] - bounds[1]) - 0.91) < 0.04
        assert "其他参数" in cli("hd-render", *args, "--background", "none", code=2)
    other = tmp_path / "replacement.png"
    make_raw(other, 1024)
    assert "未覆盖" in cli("hd-import", *base, "--raw", other, code=2)


@pytest.mark.parametrize(("perspective", "size"), [("topdown4", 512), ("iso8", 1024)])
def test_hd_assemble_mirror_and_frame_order(tmp_path, perspective, size):
    # Synthetic local input, no cloud calls. Full-size test exercises maximum canvas allocation.
    base = options(tmp_path, perspective)
    root = tmp_path / f"project/chibi_32/{perspective}/walk/hd"
    assert "请先渲染" in cli("hd-assemble", *base, "--size", size, code=2)
    for direction in pixel.CANONICAL[perspective]:
        for number in range(1, 9):
            key = pixel_frames.frame_key(direction, number)
            raw = root / "raw" / key
            raw.mkdir(parents=True)
            original = raw / "original"
            Image.new("RGB", (16, 16), "red").save(original, format="PNG")
            receipt = {"rawSha256": pixel.digest(original)}
            pixel.write_json(raw / "import.json", receipt)
            dest = root / "frames" / str(size) / key
            dest.mkdir(parents=True)
            frame = Image.new("RGBA", (size, size))
            frame.putpixel((number, number), (255, number, 0, 255))
            output = dest / "frame.png"
            frame.save(output)
            pixel.write_json(
                dest / "qc.json",
                {
                    "frameSha256": pixel.digest(output),
                    "frameSize": [size, size],
                    "source": receipt,
                    "settings": {},
                    "footPivot": [size // 2, round(size * 27 / 32)],
                    "technicalPass": True,
                },
            )
    report = cli("hd-assemble", *base, "--size", size)
    rows = report["rows"]
    assert report["atlasSize"] == [8 * size, len(rows) * size]
    assert len(report["frames"]) == 8 * len(rows) and report["technicalPass"]
    with Image.open(report["output"]) as image:
        for direction, source in pixel_frames.MIRRORS[perspective].items():
            src, dst = rows.index(source) * size, rows.index(direction) * size
            for n in (1, 8):
                x = (n - 1) * size
                expected = ImageOps.mirror(image.crop((x, src, x + size, src + size)))
                assert expected.getpixel((size - 1 - n, n)) == (255, n, 0, 255)
                assert (
                    ImageChops.difference(
                        expected, image.crop((x, dst, x + size, dst + size))
                    ).getbbox(alpha_only=False)
                    is None
                )


def test_hd_low_source_is_not_native_even_with_explicit_upscale(tmp_path):
    raw = tmp_path / "raw.png"
    make_raw(raw, 256)
    _, qc = pixel_frames.normalized(raw, 512, 27, 32, "ff00ff", 40, True)
    assert qc["foregroundScale"] > 1
    assert set(qc["qualityFlags"]) == {
        "sourceBelowTargetSize",
        "foregroundUpscaled",
        "sourceForegroundTooSmall",
    }
    assert not qc["technicalPass"] and not qc["nativeResolutionMet"]


def test_hd_large_canvas_small_foreground(tmp_path):
    raw = tmp_path / "tiny-subject.png"
    image = Image.new("RGB", (1024, 1024), pixel_frames.MAGENTA)
    ImageDraw.Draw(image).rectangle((500, 500, 566, 609), fill="blue")
    image.save(raw)
    _, qc = pixel_frames.normalized(raw, 1024, 58, 64, "ff00ff", 40, False)
    assert qc["nativeCanvasResolutionMet"] and qc["sourceForegroundSize"] == [67, 110]
    assert not qc["nativeResolutionMet"] and not qc["technicalPass"]


def test_magenta_despill_only_changes_fringe():
    source = Image.new("RGB", (24, 24), pixel_frames.MAGENTA)
    draw = ImageDraw.Draw(source)
    draw.rectangle((2, 2, 21, 21), fill=(210, 42, 165))
    protected = {
        (2, 10): (44, 19, 4),  # brown hair
        (2, 11): (151, 72, 44),  # warm red hair
        (2, 12): (55, 71, 185),  # blue cloth
        (2, 13): (84, 47, 152),  # deep blue-violet, weak red excess
    }
    for pos, color in protected.items():
        source.putpixel(pos, color)
    rgba, alpha, keyed = pixel_frames.mask_foreground(source, "ff00ff", 40)
    assert keyed and alpha.getpixel((0, 0)) == 0
    for x in range(2, 6):
        r, g, b, a = rgba.getpixel((x, 8))
        assert min(r, b) - g < 75  # 4 px synthetic bleed, incl. asymmetric compressed colors
        assert r - b == 45 and a == 255
    assert rgba.getpixel((6, 8)) == (210, 42, 165, 255)
    for pos, color in protected.items():
        assert rgba.getpixel(pos) == color + (255,)


def test_magenta_despill_preserves_transparent_png(tmp_path):
    source = Image.new("RGBA", (12, 12), (255, 0, 255, 0))
    source.putpixel((3, 3), (255, 0, 255, 91))
    source.putpixel((3, 4), (192, 40, 160, 255))
    source.putpixel((4, 4), (255, 0, 255, 255))
    path = tmp_path / "alpha.png"
    source.save(path)
    with Image.open(path) as png:
        rgba, alpha, keyed = pixel_frames.mask_foreground(png, "ff00ff", 40)
    assert not keyed and alpha.tobytes() == source.getchannel("A").tobytes()
    assert rgba.tobytes() == source.tobytes()
