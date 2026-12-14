"""Offline pixel workflow; generation remains an explicit MCP client action."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

UPSTREAM = "8cacabad295844f3895642c331fbdcb8c5fbe552"
MIN_SCALE = 10
MAX_BYTES = 20 * 1024**2
CANONICAL = {"iso8": ("S", "SE", "E", "NE", "N"), "topdown4": ("S", "E", "N")}
FPS = {"walk": 9, "run": 12, "idle": 6}
FORMATS = ["PNG", "JPEG", "WEBP"]
PINNED_FILES = {
    "LICENSE": "ae3424b998ebc51eba22cd4e192c46a30463cde8398a7535c7c1366561b54841",
    "tools/extract_nb3_strip.py": "5ac2cad1e8063197750c8ff0873a7ee59a362a2da54d10b2cb3a51b1450380eb",
    "tools/assemble_sheet.py": "73a4ea14996e849be8b13d1993b1fdd5cbb0e23b1548e6b2d93a701f220ec656",
    "tools/stabilize_strip.py": "be10f90a9919b1a0c7a19c1f6d07d20755835a32db23515a505a67da247d8f81",
}


@dataclass(frozen=True)
class Archetype:
    cell: int
    foot_y: int
    grid: tuple[int, int]
    card_scale: int
    card_set_sha256: str


ARCHETYPES = {
    "studio_64": Archetype(
        64, 58, (180, 135), 12, "eee4ed86a2d9bcbd682c7d53f2a04136a288317eb3d7b49cc42548a1cab3965b"
    ),
    "chibi_32": Archetype(
        32, 27, (104, 78), 21, "9f5470462e109a4d1650cf614c487edf603be78b6b54079130f36f3cc18b931a"
    ),
    "cozy_48": Archetype(
        48, 40, (140, 105), 15, "90bee758b6b34f71d3b9b21051dd7c817559b301f535b2c5a331c8dd86712f16"
    ),
}


def upstream_file(checkout: Path, relative: str) -> Path:
    path = checkout / relative
    if path.resolve() != path or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError(f"上游文件缺失或为链接：{relative}")
    return path


def pinned_bytes(checkout: Path, relative: str) -> bytes:
    data = upstream_file(checkout, relative).read_bytes()
    if hashlib.sha256(data).hexdigest() != PINNED_FILES[relative]:
        raise ValueError(f"上游文件与固定版本不一致：{relative}")
    return data


def card_path(arch: str, perspective: str, cycle: str, direction: str) -> str:
    return f"mannequins/{arch}/{perspective}/cards/ref2_{cycle}_{direction}_2x4.png"


def validate_checkout(checkout: Path, project: Path, arch: str) -> None:
    if project.is_relative_to(checkout):
        raise ValueError("请把项目输出放在上游检出目录之外。")
    if not checkout.is_dir():
        raise ValueError(f"没有找到上游目录 {checkout}；请独立下载固定版本 {UPSTREAM}。")
    pinned_bytes(checkout, "LICENSE")
    paths = sorted(
        card_path(arch, perspective, cycle, direction)
        for perspective, dirs in CANONICAL.items()
        for cycle in FPS
        for direction in dirs
    )
    # Manifest encoding matches sorted `sha256sum` lines relative to upstream root.
    manifest = "".join(f"{digest(upstream_file(checkout, p))}  {p}\n" for p in paths).encode(
        "ascii"
    )
    if hashlib.sha256(manifest).hexdigest() != ARCHETYPES[arch].card_set_sha256:
        raise ValueError(f"{arch} 姿势卡与固定版本 {UPSTREAM} 不一致。")


def checked_child(root: Path, *parts: str) -> Path:
    path = root.joinpath(*parts)
    if path.resolve() != path:
        raise ValueError(f"项目文件不能通过符号链接访问：{path}")
    return path


def read_image(path: Path) -> tuple[int, int]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError(f"图片须为不超过 20 MiB 的本机普通文件：{path}")
    with Image.open(path, formats=FORMATS) as image:
        if image.width * image.height > 25_000_000 or getattr(image, "is_animated", False):
            raise ValueError("仅支持 2500 万像素以内的静态图片。")
        if image.getexif().get(274, 1) != 1:
            raise ValueError("请先把 EXIF 方向归一化，再使用此图片。")
        image.load()
        return image.size


def media_image(path: str) -> Path:
    from .paths import IMAGE_FORMATS, reference_path

    local = Path(path).expanduser()
    if "/" in path and not local.is_absolute():
        source = local.absolute()
    else:
        try:
            source = reference_path(path)
        except ValueError:
            if "/" in path or not local.is_file():
                raise
            source = local.absolute()  # retain compatibility with existing CLI invocations
    if source.suffix.lower() not in IMAGE_FORMATS:
        raise ValueError("图片扩展名须为 PNG、JPG、JPEG 或 WebP。")
    read_image(source)
    return source.resolve()


def raw_geometry(path: Path, allow_low_scale: bool, grid: tuple[int, int] = (180, 135)) -> dict:
    width, height = read_image(path)
    sx, sy = width / grid[0], height / grid[1]
    if abs(sx / sy - 1) >= 0.03:
        raise ValueError(f"实际尺寸 {width}×{height} 不符合 4:3（误差须小于 3%）。")
    meets_minimum = min(sx, sy) >= MIN_SCALE
    if not meets_minimum and not allow_low_scale:
        raise ValueError(
            f"实际尺寸 {width}×{height} 仅 {min(sx, sy):.2f}×，低于 10×；"
            "可用 --allow-low-scale 探索，但 QC 不通过。"
        )
    return {
        "size": [width, height],
        "virtualGrid": list(grid),
        "scale": [sx, sy],
        "aspectRatioMatched": True,
        "meetsMinimumScale": meets_minimum,
    }


def read_result(path: Path) -> dict:
    result = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(result, dict) and "result" in result:
        if result.get("status", "succeeded") != "succeeded":
            raise ValueError("MCP 任务尚未成功。请查询原任务，不要重复提交。")
        result = result["result"]
    if not isinstance(result, dict) or not isinstance(result.get("path"), str):
        raise ValueError("--result 需要成功任务的 JSON 或 result 对象，且包含 path。")
    if result.get("references_verified") is not True or result.get("reference_count") != 2:
        raise ValueError("MCP 没有验证有序双参考图；请检查原任务，不要自动重试。")
    if not Path(result["path"]).is_absolute():
        raise ValueError("MCP 的 result.path 必须是绝对路径。")
    return result


def resolve_result(args, root, slot):
    from .binding import bound_result

    if getattr(args, "task_id", None) is not None:
        return bound_result(root, slot, args.task_id)
    if args.result:
        result = read_result(args.result.expanduser())
        return bound_result(root, slot, result.get("task_id"), supplied=result)
    return None


def payload(
    ref1: Path, ref2: Path, target: Path, perspective: str, direction: str, arch: str
) -> dict:
    camera = "2:1 isometric" if perspective == "iso8" else "three-quarter top-down"
    face = (
        "Show the rear of hair and clothing only; no eyes or face."
        if direction in {"N", "NE"}
        else "Use expressive jewel-like 2×3 pixel eyes where visible; avoid heavy brows and mouths."
        if arch == "studio_64"
        else "Use simple 1×2 dark pixel eyes; omit white sclera, heavy brows, and a cartoon mouth."
    )
    grid_w, grid_h = ARCHETYPES[arch].grid
    return {
        "prompt": (
            f"Draw eight {camera} sprite frames facing {direction}. "
            "Image 1 is the character identity and palette; Image 2 is the exact pose and grid guide. "
            "Replace each gray figure in Image 2 with that character. Keep all joint and foot "
            "positions, body size, and stride order. Use 4 columns by 2 rows, frames 1–4 "
            f"across the top and 5–8 across the bottom, on the {grid_w}×{grid_h} virtual grid of Image 2. "
            "Keep clear space between slots; use crisp square pixel blocks and solid #FF00FF "
            "background. No labels, shadows, blur, antialiasing, or magenta on the character. "
            "Allow natural head and shoulder movement. Keep boots and each leg readable. "
            f"{face} Aim for high resolution at 4:3."
        ),
        "reference_images": [str(ref1), str(ref2)],
        "aspect_ratio": "4:3",
        "output_path": str(target),
    }


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run_upstream(checkout: Path, temp: Path, name: str, *args: str) -> dict:
    # Copy only the audited tools into a private folder; do not import from the checkout or cwd.
    tools = temp / "tools"
    tools.mkdir()
    for tool in (name, "stabilize_strip.py") if name == "assemble_sheet.py" else (name,):
        (tools / tool).write_bytes(pinned_bytes(checkout, f"tools/{tool}"))
    runner = (
        "import runpy, sys; from pathlib import Path; "
        "sys.argv.pop(0); sys.path.insert(0, str(Path(sys.argv[0]).parent)); "
        "runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-c", runner, str(tools / name), *args],
        capture_output=True,
        text=True,
        timeout=90,
    )
    if name == "assemble_sheet.py" and proc.returncode == 2 and proc.stdout.strip():
        report = json.loads(proc.stdout)
        if report.get("qc", {}).get("pass") is False:
            return report
    if proc.returncode:
        if "No module named 'numpy'" in proc.stderr:
            raise ValueError("缺少 NumPy，请用项目的 pixel 可选依赖安装。")
        raise ValueError(f"上游 {name} 执行失败：{proc.stderr.strip()}")
    return json.loads(proc.stdout)


def extract(
    checkout: Path, root: Path, direction: str, card: Path, allow_low: bool, arch: str
) -> dict:
    spec = ARCHETYPES[arch]
    raw_dir = checked_child(root, "raw", direction)
    raw = checked_child(raw_dir, "original")
    geometry = raw_geometry(raw, allow_low, spec.grid)
    receipt_path = checked_child(raw_dir, "import.json")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    raw_hash = digest(raw)
    card_hash = digest(card)
    if receipt["rawSha256"] != raw_hash or receipt["ref2Sha256"] != card_hash:
        raise ValueError("raw 或姿势卡与导入记录不一致。请用新项目重新导入正确的原图。")
    strips = checked_child(root, "strips")
    strips.mkdir(parents=True, exist_ok=True)
    strip = checked_child(strips, f"sprite_{direction}_2x4.png")
    qc_path = checked_child(strips, f"{direction}.qc.json")
    with tempfile.TemporaryDirectory(dir=strips) as work:
        temp = Path(work)
        output = temp / "strip.png"
        qc = run_upstream(
            checkout,
            temp,
            "extract_nb3_strip.py",
            "--input",
            str(raw),
            "--archetype",
            arch,
            "--layout",
            "2x4",
            "--ref2",
            str(card),
            "--output",
            str(output),
        )
        if read_image(output) != (8 * spec.cell, spec.cell):
            raise ValueError("上游未生成预期尺寸的帧条。")
        flags = []
        if not geometry["meetsMinimumScale"]:
            flags.append("belowMinimumScale")
        if len(qc["frames"]) != 8 or any(
            not frame["h"] or not frame["w"] for frame in qc["frames"]
        ):
            flags.append("emptyFrame")
        if qc["leak_pct"] > 2.5 or qc["var_score"] > 3.0:
            flags.append("pixelGridDrift")
        qc.update(
            out=str(strip),
            direction=direction,
            input=geometry,
            rawSha256=raw_hash,
            stripSha256=digest(output),
            ref2Sha256=card_hash,
            referenceVerification=receipt["referenceVerification"],
            qualityFlags=flags,
            technicalPass=not flags,
            visualReviewRequired=True,
        )
        write_json(temp / "qc.json", qc)
        output.replace(strip)
        (temp / "qc.json").replace(qc_path)
    return qc


def assemble(checkout: Path, root: Path, perspective: str, cycle: str, arch: str) -> dict:
    spec = ARCHETYPES[arch]
    strips = checked_child(root, "strips")
    missing = [
        d for d in CANONICAL[perspective] if not checked_child(strips, f"{d}.qc.json").is_file()
    ]
    if missing:
        raise ValueError(f"尚未提取这些方向：{', '.join(missing)}。")
    directions = {}
    for direction in CANONICAL[perspective]:
        qc = json.loads(checked_child(strips, f"{direction}.qc.json").read_text(encoding="utf-8"))
        if qc["stripSha256"] != digest(checked_child(strips, f"sprite_{direction}_2x4.png")) or qc[
            "rawSha256"
        ] != digest(checked_child(root, "raw", direction, "original")):
            raise ValueError(f"方向 {direction} 的图片已改变，请重新运行 extract。")
        directions[direction] = qc
    out = checked_child(root, "out")
    out.mkdir(parents=True, exist_ok=True)
    sheet = checked_child(out, f"{cycle}.png")
    meta = checked_child(out, f"{cycle}.meta.json")
    with tempfile.TemporaryDirectory(dir=out) as work:
        temp = Path(work)
        output = temp / "sheet.png"
        report = run_upstream(
            checkout,
            temp,
            "assemble_sheet.py",
            "--perspective",
            perspective,
            "--archetype",
            arch,
            "--input-dir",
            str(strips),
            "--prefix",
            "sprite",
            "--output",
            str(output),
        )
        if read_image(output) != (8 * spec.cell, (8 if perspective == "iso8" else 4) * spec.cell):
            raise ValueError("上游未生成预期尺寸的整表。")
        report.update(
            output=str(sheet),
            metaFile=str(meta),
            upstreamCommit=UPSTREAM,
            cycle=cycle,
            recommendedFps=FPS[cycle],
            footPivot=[spec.cell // 2, spec.foot_y],
            sheetSha256=digest(output),
            extraction=directions,
            technicalPass=bool(report["qc"]["pass"])
            and all(qc["technicalPass"] for qc in directions.values()),
            visualReviewRequired=True,
        )
        write_json(temp / "meta.json", report)
        output.replace(sheet)
        (temp / "meta.json").replace(meta)
    return report


def execute(args: argparse.Namespace) -> dict:
    checkout = args.upstream.expanduser().resolve()
    project = args.project.expanduser().resolve()
    arch = args.archetype
    spec = ARCHETYPES[arch]
    root = checked_child(project, arch, args.perspective, args.cycle)
    if args.action == "export" or args.action.startswith("hd-"):
        from .pixel_frames import execute_frames

        return execute_frames(args, checkout, project, root)
    validate_checkout(checkout, project, arch)
    if args.action == "assemble":
        return assemble(checkout, root, args.perspective, args.cycle, arch)
    direction = args.direction
    if direction not in CANONICAL[args.perspective]:
        raise ValueError(
            f"{args.perspective} 只接受源方向：{', '.join(CANONICAL[args.perspective])}。"
        )
    card = upstream_file(checkout, card_path(arch, args.perspective, args.cycle, direction))
    if read_image(card) != tuple(n * spec.card_scale for n in spec.grid):
        raise ValueError("上游姿势卡尺寸不符合预期。")
    raw_dir = checked_child(root, "raw", direction)
    original = checked_child(raw_dir, "original")
    incoming = checked_child(root, "incoming", f"{direction}_2x4.png")
    if args.action == "plan":
        ref1 = media_image(args.ref1)
        if ref1 == card or digest(ref1) == digest(card):
            raise ValueError("角色参考图不能与姿势卡相同。")
        if original.exists() or incoming.exists():
            raise ValueError("已有原图或输出；请继续导入/提取，勿重复生成。")
        from .binding import issue

        return issue(
            root, direction, payload(ref1, card, incoming, args.perspective, direction, arch)
        )
    if args.action == "extract":
        return extract(checkout, root, direction, card, args.allow_low_scale, arch)
    # Import is explicit. Publish the original + receipt together, without replacing either.
    result = resolve_result(args, root, direction)
    raw = incoming
    if args.raw:
        candidate = args.raw.expanduser()
        raw = media_image(str(candidate)) if candidate.name == str(candidate) else candidate
    if result:
        raw = Path(result["path"])
    if original.exists() and not args.raw and not result:
        receipt = json.loads(checked_child(raw_dir, "import.json").read_text(encoding="utf-8"))
        if receipt["rawSha256"] != digest(original):
            raise ValueError("已有原图已改变。")
        return receipt
    geometry = raw_geometry(raw, args.allow_low_scale, spec.grid)
    if result and (
        result.get("aspect_ratio_matched") is not True
        or [result.get("width"), result.get("height")] != geometry["size"]
    ):
        raise ValueError("MCP 报告的宽高比或尺寸与本地图片不一致。")
    verification = (
        {"source": "mcp-bound", "referenceCount": 2, "referencesVerified": True}
        if result
        else {"source": "manual", "referenceCount": None, "referencesVerified": None}
    )
    if original.exists():
        receipt = json.loads(checked_child(raw_dir, "import.json").read_text(encoding="utf-8"))
        if receipt["rawSha256"] == digest(raw) == digest(original) and (
            not result or verification == receipt["referenceVerification"]
        ):
            return receipt
        raise ValueError("已有相同方向的原图或导入记录，请保留现有项目并另建项目。")
    raw_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=raw_dir.parent) as work:
        stage = Path(work) / "import"
        stage.mkdir()
        shutil.copyfile(raw, stage / "original")
        if result and digest(stage / "original") != result["output_sha256"]:
            raise ValueError("导入期间原图已变化。")
        receipt = {
            "direction": direction,
            "raw": str(original),
            "input": geometry,
            "rawSha256": digest(stage / "original"),
            "ref2Sha256": digest(card),
            "referenceVerification": verification,
            "bindingVerified": bool(result),
            "planId": result["plan_id"] if result else None,
            "taskId": result["task_id"] if result else None,
        }
        write_json(stage / "import.json", receipt)
        stage.rename(raw_dir)
    return receipt


def add_commands(commands) -> None:
    from .pixel_frames import add_frame_options

    pixel = commands.add_parser("pixel", help="离线拆帧、镜像和质检（不发起生图）")
    actions = pixel.add_subparsers(dest="action", required=True)
    for action in (
        "plan",
        "import",
        "extract",
        "assemble",
        "export",
        "hd-plan",
        "hd-import",
        "hd-render",
        "hd-assemble",
    ):
        cmd = actions.add_parser(action)
        data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        cmd.add_argument(
            "--upstream",
            type=Path,
            default=data_home / "codex-google-media/nb3-pixel-character-craft",
            help="固定版本的独立 Git 检出或解压目录",
        )
        cmd.add_argument("--project", required=True, type=Path, help="每个角色独立的输出目录")
        cmd.add_argument("--archetype", default="studio_64", choices=ARCHETYPES)
        cmd.add_argument("--perspective", required=True, choices=CANONICAL)
        cmd.add_argument("--cycle", default="walk", choices=FPS)
        if action in {"plan", "import", "extract"}:
            cmd.add_argument("--direction", required=True, choices=CANONICAL["iso8"])
        if action == "plan":
            cmd.add_argument("--ref1", required=True)
        if action == "import":
            raw = cmd.add_mutually_exclusive_group()
            raw.add_argument("--raw", type=Path, help="已有原图（双参考未核实）")
            raw.add_argument("--result", type=Path, help="保存的 MCP 成功任务 JSON")
            raw.add_argument("--task-id", help="本机已绑定计划的成功任务 ID")
        if action in {"import", "extract"}:
            cmd.add_argument("--allow-low-scale", action="store_true", help="仅探索；QC 仍不通过")
        add_frame_options(cmd, action)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    try:
        result = execute(args)
    except (
        ValueError,
        OSError,
        KeyError,
        Image.DecompressionBombError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(2, f"pixel: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("technicalPass") is False:
        raise SystemExit(3)
