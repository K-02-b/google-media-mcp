"""Typed MCP surface for the same offline actions as the CLI."""

import argparse
import asyncio
from pathlib import Path
from typing import Literal

from . import pixel
from .config import BASE
from .paths import local_path

Perspective = Literal["iso8", "topdown4"]
Archetype = Literal["studio_64", "chibi_32", "cozy_48"]
Cycle = Literal["walk", "idle", "run"]
Direction = Literal["S", "SE", "E", "NE", "N", "NW", "W", "SW"]
Frame = Literal[1, 2, 3, 4, 5, 6, 7, 8]
Size = Literal[512, 1024]


DEFAULTS = {
    "plan": ({"direction", "ref1"}, {}),
    "import": ({"direction"}, {"raw": None, "task_id": None, "allow_low_scale": False}),
    "extract": ({"direction"}, {"allow_low_scale": False}),
    "assemble": (set(), {}),
    "export": (set(), {"direction": None, "frame": None, "size": None, "scale": None}),
    "hd-plan": ({"direction", "frame", "ref1"}, {}),
    "hd-import": ({"direction", "frame"}, {"raw": None, "task_id": None}),
    "hd-render": (
        {"direction", "frame", "size"},
        {"background": "ff00ff", "tolerance": 40, "allow_upscale": False},
    ),
    "hd-assemble": ({"size"}, {}),
}


def action_schema(name, original):
    schema = dict(original, additionalProperties=False)
    if name not in {"google_pixel", "google_pixel_hd"}:
        return schema
    common = {"action", "project", "perspective", "archetype", "cycle", "upstream"}
    cases = []
    for action, (required, optional) in DEFAULTS.items():
        if action.startswith("hd-") != (name == "google_pixel_hd"):
            continue
        allowed = common | required | optional.keys()
        properties = {key: False for key in sorted(schema["properties"].keys() - allowed)}
        properties.update({key: {"not": {"type": "null"}} for key in sorted(allowed - common)})
        properties["action"] = {"const": action.removeprefix("hd-")}
        case = {"properties": properties, "required": ["action", *sorted(required)]}
        if action == "export":
            case["oneOf"] = [{"required": ["size"]}, {"required": ["scale"]}]
        elif action in {"import", "hd-import"}:
            case["not"] = {"required": ["raw", "task_id"]}
        cases.append(case)
    return dict(schema, oneOf=cases)


def perform(action, project, perspective, archetype, cycle, upstream, options):
    required, defaults = DEFAULTS[action]
    given = {key: value for key, value in options.items() if value is not None}
    if set(given) - required - set(defaults) or required - set(given):
        raise ValueError(f"{action} 的参数组合无效；必填：{', '.join(sorted(required)) or '无'}。")
    if action in {"import", "hd-import"} and "raw" in given and "task_id" in given:
        raise ValueError("raw 和 task_id 只能选一个。")
    if action == "export" and (("size" in given) == ("scale" in given)):
        raise ValueError("size 和 scale 必须二选一。")
    if action == "export":
        if "direction" in given:
            given["direction"] = [given["direction"]]
        if "frame" in given:
            given["frame"] = [given["frame"]]
    if "background" in given:
        from .pixel_frames import background_key

        given["background"] = background_key(given["background"])
    if "tolerance" in given and not 0 <= given["tolerance"] <= 64:
        raise ValueError("tolerance 必须为 0–64。")
    if action == "import" and given.get("raw"):
        given["raw"] = Path(given["raw"])
    if upstream is None:
        import os

        upstream = (
            Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
            / "codex-google-media/nb3-pixel-character-craft"
        )
    project = local_path(project, BASE / "pixel-projects")
    return pixel.execute(
        argparse.Namespace(
            action=action,
            project=project,
            perspective=perspective,
            archetype=archetype,
            cycle=cycle,
            upstream=Path(upstream),
            result=None,
            **(defaults | given),
        )
    )


async def google_pixel(
    action: Literal["plan", "import", "extract", "assemble", "export"],
    project: str,
    perspective: Perspective,
    archetype: Archetype = "studio_64",
    cycle: Cycle = "walk",
    upstream: str | None = None,
    direction: Direction | None = None,
    frame: Frame | None = None,
    ref1: str | None = None,
    raw: str | None = None,
    task_id: str | None = None,
    allow_low_scale: bool | None = None,
    size: Size | None = None,
    scale: int | None = None,
) -> dict:
    """离线像素角色。plan(direction, ref1) 返回可直接给 google_image 的 4:3 参数；import(direction, task_id 或 raw) 保留原图；extract(direction) 拆帧；assemble() 镜像组装；export(size=512/1024 或整数 scale，可选 direction/frame) 最近邻导出，不增加细节。import/extract 可显式 allow_low_scale 仅预览。除 plan 外返回文件路径、来源或 QC。project 为项目名或绝对路径。不会生图。"""
    return await asyncio.to_thread(
        perform,
        action,
        project,
        perspective,
        archetype,
        cycle,
        upstream,
        dict(
            direction=direction,
            frame=frame,
            ref1=ref1,
            raw=raw,
            task_id=task_id,
            allow_low_scale=allow_low_scale,
            size=size,
            scale=scale,
        ),
    )


async def google_pixel_hd(
    action: Literal["plan", "import", "render", "assemble"],
    project: str,
    perspective: Perspective,
    archetype: Archetype = "studio_64",
    cycle: Cycle = "walk",
    upstream: str | None = None,
    direction: Direction | None = None,
    frame: Frame | None = None,
    ref1: str | None = None,
    raw: str | None = None,
    task_id: str | None = None,
    size: Size | None = None,
    background: str | None = None,
    tolerance: int | None = None,
    allow_upscale: bool | None = None,
) -> dict:
    """离线高清角色。plan(direction, frame, ref1) 给 google_image 的 1:1 双参考参数；import(direction, frame, task_id 或 raw) 不生图；render(direction, frame, size=512/1024) 透明化与脚底对齐，可选 background/tolerance，放大仅预览；assemble(size) 须已渲染全部源帧。返回参数或路径及 QC；目检不可省略。"""
    return await asyncio.to_thread(
        perform,
        "hd-" + action,
        project,
        perspective,
        archetype,
        cycle,
        upstream,
        dict(
            direction=direction,
            frame=frame,
            ref1=ref1,
            raw=raw,
            task_id=task_id,
            size=size,
            background=background,
            tolerance=tolerance,
            allow_upscale=allow_upscale,
        ),
    )
