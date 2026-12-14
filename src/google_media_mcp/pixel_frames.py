"""Pixel frame export and one-pose-per-image HD workflow, entirely offline."""

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps

from .pixel import (
    ARCHETYPES,
    CANONICAL,
    FPS,
    card_path,
    checked_child,
    digest,
    media_image,
    read_image,
    resolve_result,
    upstream_file,
    validate_checkout,
    write_json,
)

MIRRORS = {"iso8": {"NW": "NE", "W": "E", "SW": "SE"}, "topdown4": {"W": "E"}}
FRAMES = tuple(range(1, 9))
SIZES = (512, 1024)
MAGENTA = (255, 0, 255)


def rows_for(perspective):
    return (*CANONICAL[perspective], *MIRRORS[perspective])


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def frame_key(direction, frame):
    return f"{direction}_{frame:02d}"


def export_pixel(args, root):
    spec = ARCHETYPES[args.archetype]
    size = args.size or args.scale * spec.cell
    if not spec.cell <= size <= 4096:
        raise ValueError("导出边长必须介于原始帧大小和 4096；倍率须为正整数。")
    rows = rows_for(args.perspective)
    selected = tuple(dict.fromkeys(args.direction or rows))
    if any(direction not in rows for direction in selected):
        raise ValueError(f"可导出的方向：{', '.join(rows)}。")
    frames = tuple(dict.fromkeys(args.frame or FRAMES))
    sheet = checked_child(root, "out", f"{args.cycle}.png")
    meta = checked_child(root, "out", f"{args.cycle}.meta.json")
    qc = load_json(meta)
    expected = (spec.cell * 8, spec.cell * len(rows))
    if (
        read_image(sheet) != expected
        or qc["rows"] != list(rows)
        or qc["cellSize"] != [spec.cell, spec.cell]
        or qc["cols"] != 8
        or qc["perspective"] != args.perspective
        or qc["archetype"] != args.archetype
        or qc["cycle"] != args.cycle
        or qc["sheetSize"] != list(expected)
    ):
        raise ValueError("来源图集与元数据不匹配，请重新 assemble。")
    sheet_hash = digest(sheet)
    if qc.get("sheetSha256", sheet_hash) != sheet_hash:
        raise ValueError("来源图集已变化，请重新 assemble。")
    # Different subsets can be exported without overwriting a previous batch.
    label = (
        f"{size}px"
        if selected == rows and frames == FRAMES
        else (f"{size}px-{'-'.join(selected)}-f{'-'.join(map(str, frames))}")
    )
    dest = checked_child(root, "exports", label)
    if dest.exists():
        raise ValueError(f"导出目录已存在，未覆盖：{dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    pivot = [round(value * size / spec.cell) for value in qc["footPivot"]]
    report = {
        "mode": "pixel-nearest",
        "frameSize": [size, size],
        "sourceFrameSize": [spec.cell] * 2,
        "scale": size / spec.cell,
        "addsDetail": False,
        "fps": qc["recommendedFps"],
        "footPivot": pivot,
        "technicalPass": qc["technicalPass"],
        "qc": qc["qc"],
        "source": {"sheet": str(sheet), "metadata": str(meta), "sha256": sheet_hash},
        "visualReviewRequired": True,
        "output": str(dest),
        "frames": [],
    }
    with tempfile.TemporaryDirectory(dir=dest.parent) as work, Image.open(sheet) as im:
        stage = Path(work) / "export"
        stage.mkdir()
        for direction in selected:
            y = rows.index(direction) * spec.cell
            (stage / direction).mkdir()
            for frame in frames:
                x = (frame - 1) * spec.cell
                filename = f"{direction}/{frame:02d}.png"
                tile = im.crop((x, y, x + spec.cell, y + spec.cell)).convert("RGBA")
                tile.resize((size, size), Image.Resampling.NEAREST).save(stage / filename)
                report["frames"].append(
                    {
                        "direction": direction,
                        "frame": frame,
                        "path": filename,
                        "mirroredFrom": MIRRORS[args.perspective].get(direction),
                    }
                )
        write_json(stage / "manifest.json", report)
        stage.rename(dest)
    return report


def make_pose(card, spec, frame):
    col, row = (frame - 1) % 4, (frame - 1) // 4
    width = spec.grid[0] * spec.card_scale // 4
    height = spec.grid[1] * spec.card_scale
    split = (spec.grid[1] // 2) * spec.card_scale
    if read_image(card) != (width * 4, height):
        raise ValueError("姿势卡尺寸不符合预期。")
    top, bottom = (0, split) if row == 0 else (split, height)
    with Image.open(card) as image:
        pose = image.crop((col * width, top, (col + 1) * width, bottom)).convert("RGB")
    square = Image.new("RGB", (max(pose.size),) * 2, MAGENTA)
    square.paste(pose, ((square.width - pose.width) // 2, (square.height - pose.height) // 2))
    return square


def hd_plan(args, checkout, project, root, key):
    incoming = checked_child(root, "incoming", f"{key}.png")
    if incoming.exists() or checked_child(root, "raw", key).exists():
        raise ValueError("该帧已有原图或输出；请继续导入/渲染，勿重复生成。")
    validate_checkout(checkout, project, args.archetype)
    card = upstream_file(
        checkout, card_path(args.archetype, args.perspective, args.cycle, args.direction)
    )
    pose_file = checked_child(root, "poses", f"{key}.png")
    ref = media_image(args.ref1)
    pose = make_pose(card, ARCHETYPES[args.archetype], args.frame)
    if ref in {pose_file, card} or digest(ref) == digest(card):
        raise ValueError("角色参考图不能是同一姿势卡。")
    pose_file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pose_file.parent) as work:
        stage = Path(work) / "pose.png"
        pose.save(stage)
        if digest(ref) == digest(stage):
            raise ValueError("角色参考图不能是同一姿势图。")
        try:
            pose_file.hardlink_to(stage)  # publish without replacing a previous identical pose
        except FileExistsError:
            if digest(stage) != digest(pose_file):
                raise ValueError("已有不同的姿势图，未覆盖；请检查项目目录。") from None
    facing = {"S": "South", "SE": "Southeast", "E": "East", "NE": "Northeast", "N": "North"}
    camera = "2:1 isometric" if args.perspective == "iso8" else "three-quarter top-down"
    back = (
        " Show only the back of the head and outfit, no eyes or face."
        if args.direction in {"N", "NE"}
        else ""
    )
    from .binding import issue

    return issue(
        root,
        key,
        {
            "prompt": (
                f"Create exactly ONE full-body high-resolution game sprite, facing {facing[args.direction]} "
                f"in {camera} view, pose {args.frame} of the {args.cycle} cycle. "
                "Image 1 is identity, proportions, outfit, and palette. Image 2 is the pose: "
                "reproduce the limb positions and facing of that single mannequin, not its gray colors. "
                "Center the whole character, leave a clean margin around head, hands and both feet. "
                "Use flat solid #FF00FF from edge to edge, no magenta on the character, "
                "no shadows, scenery, text, borders, or extra figures. "
                "Use fine linework, refined costume textures and smooth, controlled contours. "
                "Do not reproduce chunky low-resolution pixel blocks or draw a sheet."
                f" Keep the same character design as Image 1.{back}"
            ),
            "reference_images": [str(ref), str(pose_file)],
            "aspect_ratio": "1:1",
            "output_path": str(incoming),
        },
    )


def hd_import(args, root, key):
    dest = checked_child(root, "raw", key)
    original = checked_child(dest, "original")
    receipt_path = checked_child(dest, "import.json")
    result = resolve_result(args, root, key)
    if original.exists() and not (args.raw or result):
        return validated_raw(root, key)[1]
    raw = checked_child(root, "incoming", f"{key}.png")
    if result:
        raw = Path(result["path"])
    elif args.raw:
        raw = media_image(args.raw)
    width, height = read_image(raw)
    matched = abs(width / height - 1) < 0.03
    if not matched or (
        result
        and (
            result.get("aspect_ratio_matched") is not True
            or [result.get("width"), result.get("height")] != [width, height]
        )
    ):
        raise ValueError("HD 原图必须接近 1:1（误差 <3%），且与 MCP 的报告尺寸一致。")
    verification = "mcp-bound" if result else "unknown"
    if original.exists():
        receipt = validated_raw(root, key)[1]
        if receipt["rawSha256"] == digest(raw) and (
            not result or receipt["referenceVerification"] == verification
        ):
            return receipt
        raise ValueError("该帧原图或导入记录已存在，未覆盖；使用新项目试验。")
    pose_file = checked_child(root, "poses", f"{key}.png")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        stage = Path(work) / "raw"
        stage.mkdir()
        shutil.copyfile(raw, stage / "original")
        if result and digest(stage / "original") != result["output_sha256"]:
            raise ValueError("导入期间原图已变化。")
        receipt = {
            "direction": args.direction,
            "frame": args.frame,
            "raw": str(original),
            "rawSha256": digest(stage / "original"),
            "sourceSize": [width, height],
            "referenceVerification": verification,
            "referencesVerified": True if result else None,
            "bindingVerified": bool(result),
            "planId": result["plan_id"] if result else None,
            "taskId": result["task_id"] if result else None,
            "modelVersion": result.get("model_version", "undisclosed") if result else "unknown",
            "localPoseSha256": digest(pose_file) if pose_file.is_file() else None,
        }
        write_json(stage / receipt_path.name, receipt)
        stage.rename(dest)
    return receipt


def validated_raw(root, key):
    raw = checked_child(root, "raw", key, "original")
    receipt = load_json(checked_child(root, "raw", key, "import.json"))
    if digest(raw) != receipt["rawSha256"]:
        raise ValueError(f"原图 {key} 已改变，不能恢复；请另建项目。")
    return raw, receipt


def mask_foreground(source, background, tolerance):
    rgba = source.convert("RGBA")
    alpha = rgba.getchannel("A")
    if background == "none" or (
        background == "ff00ff" and source.format == "PNG" and alpha.getextrema()[0] == 0
    ):
        return rgba, alpha, False
    key = tuple(bytes.fromhex(background.removeprefix("#")))
    diff = ImageChops.difference(rgba.convert("RGB"), Image.new("RGB", rgba.size, key))
    r, g, b = diff.split()
    distance = ImageChops.lighter(ImageChops.lighter(r, g), b)
    mask = distance.point([0 if i <= tolerance else 255 for i in range(256)])
    alpha = ImageChops.multiply(alpha, mask)
    keyed = mask.getextrema()[0] == 0
    if background == "ff00ff" and keyed:
        rgba = despill_magenta(rgba, alpha, mask)
    return rgba, alpha, keyed


def despill_magenta(rgba, alpha, mask):
    """Reduce joint red/blue excess only near pixels removed by the key."""
    # The first two pixels get full strength, then taper over two more pixels.
    inner = mask.filter(ImageFilter.MinFilter(5))
    middle = mask.filter(ImageFilter.MinFilter(7))
    outer = mask.filter(ImageFilter.MinFilter(9))
    weight = ImageChops.add(
        ImageChops.subtract(mask, inner),
        ImageChops.add(
            ImageChops.subtract(inner, middle).point([round(v * 0.8) for v in range(256)]),
            ImageChops.subtract(middle, outer).point([round(v * 0.6) for v in range(256)]),
        ),
    )
    red, green, blue, _ = rgba.split()
    weak = ImageChops.subtract(ImageChops.darker(red, blue), green)
    gap = ImageChops.difference(red, blue)
    # If one channel dominates, require more excess in the weaker channel.
    # Subtracting the same amount from R/B preserves their difference (red/blue identity).
    gate = ImageChops.subtract(weak, gap.point([v // 2 + 22 for v in range(256)]))
    strength = gate.point([min(255, v * 8) for v in range(256)])
    excess = weak.point([max(0, v - 18) for v in range(256)])
    amount = ImageChops.multiply(excess, ImageChops.multiply(strength, weight))
    amount = ImageChops.multiply(amount, alpha.point([0] + [255] * 255))
    return Image.merge(
        "RGBA", (ImageChops.subtract(red, amount), green, ImageChops.subtract(blue, amount), alpha)
    )


def normalized(raw, size, foot_y, cell, background, tolerance, allow_upscale):
    with Image.open(raw) as source:
        rgba, alpha, keyed = mask_foreground(source, background, tolerance)
    bbox = alpha.getbbox()
    if not bbox:
        raise ValueError("移除背景后没有可见前景；请检查原图或 --background。")
    flags = []
    if 0 in bbox[:2] or bbox[2] == rgba.width or bbox[3] == rgba.height:
        flags.append("sourceForegroundTouchesEdge")
    if min(rgba.size) < size:
        flags.append("sourceBelowTargetSize")
    if not keyed and rgba.getchannel("A").getextrema()[0] == 255:
        flags.append("noTransparencyDetected")
    rgba.putalpha(alpha)
    fg = rgba.crop(bbox)
    anchor = [
        size // 2,
        round(size * foot_y / cell),
    ]  # y is the lower edge of the last opaque pixel
    pad = round(size * 0.06)
    contain = min((size - 2 * pad) / fg.width, (anchor[1] - pad) / fg.height)
    foreground_met = fg.height >= (anchor[1] - pad) * 0.5 and fg.width >= size * 0.10
    if not foreground_met:
        flags.append("sourceForegroundTooSmall")
    scale = contain if allow_upscale else min(1.0, contain)
    if scale > 1:
        flags.append("foregroundUpscaled")
    scaled = (max(1, round(fg.width * scale)), max(1, round(fg.height * scale)))
    if scaled != fg.size:
        fg = fg.resize(scaled, Image.Resampling.LANCZOS)
    # Use the transformed alpha boundary (Lanczos may create faint edge pixels).
    visible = fg.getchannel("A").getbbox()
    if not visible:
        raise ValueError("缩放后前景不可见。")
    x = anchor[0] - (visible[0] + visible[2]) // 2
    y = anchor[1] - visible[3]
    canvas = Image.new("RGBA", (size, size))
    canvas.paste(fg, (x, y))
    return canvas, {
        "footPivot": anchor,
        "sourceForegroundBounds": list(bbox),
        "renderedForegroundBounds": list(canvas.getchannel("A").getbbox()),
        "foregroundScale": scale,
        "nativeCanvasResolutionMet": min(rgba.size) >= size,
        "sourceForegroundSize": [bbox[2] - bbox[0], bbox[3] - bbox[1]],
        "foregroundResolutionMet": foreground_met,
        "nativeResolutionMet": min(rgba.size) >= size and foreground_met and scale <= 1,
        "backgroundKeyApplied": keyed,
        "qualityFlags": flags,
        "technicalPass": not flags,
    }


def rendered_dir(root, size, key):
    return checked_child(root, "frames", str(size), key)


def validated_render(root, size, key):
    dest = rendered_dir(root, size, key)
    frame = checked_child(dest, "frame.png")
    report = load_json(checked_child(dest, "qc.json"))
    raw, receipt = validated_raw(root, key)
    if (
        digest(frame) != report["frameSha256"]
        or report["source"]["rawSha256"] != receipt["rawSha256"]
        or report["frameSize"] != [size, size]
        or read_image(frame) != (size, size)
    ):
        raise ValueError(f"帧 {key} 或来源 {raw} 已变化。")
    return frame, report


def hd_render(args, root, key):
    raw, receipt = validated_raw(root, key)
    dest = rendered_dir(root, args.size, key)
    settings = {
        "background": args.background,
        "tolerance": args.tolerance,
        "allowUpscale": args.allow_upscale,
    }
    if dest.exists():
        report = validated_render(root, args.size, key)[1]
        if report["settings"] != settings:
            raise ValueError("此尺寸已按其他参数输出，未覆盖；请另建项目。")
        return report
    spec = ARCHETYPES[args.archetype]
    canvas, qc = normalized(
        raw, args.size, spec.foot_y, spec.cell, args.background, args.tolerance, args.allow_upscale
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        stage = Path(work) / "frame"
        stage.mkdir()
        part = stage / "frame.png"
        canvas.save(part)
        report = {
            **qc,
            "output": str(dest / part.name),
            "frameSize": [args.size] * 2,
            "direction": args.direction,
            "frame": args.frame,
            "settings": settings,
            "frameSha256": digest(part),
            "fps": FPS[args.cycle],
            "source": receipt,
            "visualReviewRequired": True,
        }
        write_json(stage / "qc.json", report)
        stage.rename(dest)
    return report


def hd_assemble(args, root):
    rows = rows_for(args.perspective)
    mirrors = MIRRORS[args.perspective]
    size = args.size
    dest = checked_child(root, "atlases", str(size))
    if dest.exists():
        raise ValueError(f"图集目录已存在，未覆盖：{dest}")
    inputs = {frame_key(d, f): (d, f) for d in CANONICAL[args.perspective] for f in FRAMES}
    missing = [key for key in inputs if not rendered_dir(root, size, key).is_dir()]
    if missing:
        raise ValueError(f"请先渲染 {size}px 帧：{', '.join(missing)}。")
    sources = {key: validated_render(root, size, key) for key in inputs}
    settings = [report["settings"] for _, report in sources.values()]
    spec = ARCHETYPES[args.archetype]
    anchor = [size // 2, round(size * spec.foot_y / spec.cell)]
    if any(report["footPivot"] != anchor for _, report in sources.values()):
        raise ValueError("渲染帧锚点不一致。")
    # Max 8192² RGBA (256 MiB) plus one decoded tile at a time, never all frames at once.
    dimensions = (8 * size, len(rows) * size)
    canvas = Image.new("RGBA", dimensions)
    index = []
    for row, direction in enumerate(rows):
        source = mirrors.get(direction, direction)
        for frame in FRAMES:
            key = frame_key(source, frame)
            path, report = sources[key]
            x, y = (frame - 1) * size, row * size
            with Image.open(path) as tile:
                canvas.paste(ImageOps.mirror(tile) if source != direction else tile, (x, y))
            index.append(
                {
                    "direction": direction,
                    "frame": frame,
                    "sourceFrame": key,
                    "rect": [x, y, size, size],
                    "technicalPass": report["technicalPass"],
                }
            )
    flags = [] if all(item == settings[0] for item in settings) else ["mixedRenderSettings"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        stage = Path(work) / "atlas"
        stage.mkdir()
        name = f"{args.cycle}.png"
        canvas.save(stage / name)
        report = {
            "mode": "hd",
            "output": str(dest / name),
            "atlasSize": list(dimensions),
            "atlasSha256": digest(stage / name),
            "frameSize": [size, size],
            "rows": list(rows),
            "fps": FPS[args.cycle],
            "footPivot": anchor,
            "qualityFlags": flags,
            "technicalPass": not flags and all(item["technicalPass"] for item in index),
            "visualReviewRequired": True,
            "frames": index,
            "sources": {key: report for key, (_, report) in sources.items()},
        }
        write_json(stage / "manifest.json", report)
        stage.rename(dest)
    return report


def execute_frames(args, checkout, project, root):
    if project.is_relative_to(checkout):
        raise ValueError("请把项目输出放在上游目录之外。")
    if args.action == "export":
        return export_pixel(args, root)
    root = checked_child(root, "hd")
    if args.action == "hd-assemble":
        return hd_assemble(args, root)
    if args.direction not in CANONICAL[args.perspective]:
        raise ValueError(f"只能导入或规划源方向：{', '.join(CANONICAL[args.perspective])}。")
    key = frame_key(args.direction, args.frame)
    if args.action == "hd-plan":
        return hd_plan(args, checkout, project, root, key)
    if args.action == "hd-import":
        return hd_import(args, root, key)
    return hd_render(args, root, key)


def background_key(value):
    if value == "none" or re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
        return value.removeprefix("#").lower()
    raise argparse.ArgumentTypeError("背景须为 RGB 十六进制颜色（如 ff00ff）或 none。")


def add_frame_options(parser, action):
    if action == "export":
        sizes = parser.add_mutually_exclusive_group(required=True)
        sizes.add_argument("--size", type=int, choices=SIZES)
        sizes.add_argument("--scale", type=int, help="原像素的整数倍，边长最多 4096")
        parser.add_argument("--direction", action="append", choices=rows_for("iso8"))
        parser.add_argument("--frame", action="append", type=int, choices=FRAMES)
    if action in {"hd-plan", "hd-import", "hd-render"}:
        parser.add_argument("--direction", choices=CANONICAL["iso8"], required=True)
        parser.add_argument("--frame", type=int, choices=FRAMES, required=True)
    if action == "hd-plan":
        parser.add_argument("--ref1", required=True)
    if action == "hd-import":
        inputs = parser.add_mutually_exclusive_group()
        inputs.add_argument("--raw", help="已有 PNG/JPEG/WebP 文件名或本机绝对路径")
        inputs.add_argument("--result", type=Path, help="完整 MCP 成功 JSON 或 result 对象")
        inputs.add_argument("--task-id", help="本机已绑定计划的成功任务 ID")
    if action in {"hd-render", "hd-assemble"}:
        parser.add_argument("--size", type=int, choices=SIZES, required=True)
    if action == "hd-render":
        parser.add_argument("--background", type=background_key, default="ff00ff")
        parser.add_argument(
            "--tolerance", type=int, choices=range(0, 65), default=40, metavar="0..64"
        )
        parser.add_argument(
            "--allow-upscale", action="store_true", help="允许放大前景，仅预览，QC 不通过"
        )
