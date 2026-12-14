"""FastMCP stdio tools for image, speech and job management."""

import asyncio
import re
import time
from typing import Annotated, Literal

from jsonschema import Draft202012Validator
from mcp.server.fastmcp import FastMCP
from pydantic import Field

from . import binding
from .config import ALLOW_PAID_FALLBACK, INPUT, JOBS, KEY, OUTPUT, configured
from .images import file_sha256, quotas
from .jobs import ACTIVE, enqueue, read_state, states, task_key
from .paths import destination, reference_path
from .pixel_tools import action_schema, google_pixel, google_pixel_hd
from .speech import fal_configured


def status() -> dict:
    fal = fal_configured()
    info = {
        "input_dir": str(INPUT),
        "output_dir": str(OUTPUT),
        "tts_key_configured": configured(KEY),
        "tts_billing_tier": "not verified",
        "useG1Credits": False,
        "tts_primary": "google",
        "fal_key_configured": fal,
        "tts_fallback": "fal.ai on confirmed HTTP 429 only"
        if fal and ALLOW_PAID_FALLBACK
        else "disabled by default",
        "tts_allow_paid_fallback_default": ALLOW_PAID_FALLBACK,
        "tts_paid_fallback_effective_default": fal and ALLOW_PAID_FALLBACK,
    }
    try:
        info["agy_remaining_fraction"] = quotas()
    except (OSError, ValueError, KeyError, TypeError):
        info["agy_error"] = "未能查询 agy 额度，已暂停生图。"
    return info


class StrictMCP(FastMCP):
    async def list_tools(self):
        visible = [
            tool
            for tool in await super().list_tools()
            if tool.name not in {"generate_image", "google_tts_charon"}
        ]
        for tool in visible:
            tool.inputSchema = action_schema(tool.name, tool.inputSchema)
        return visible

    async def call_tool(self, name, arguments):
        # FastMCP disables low-level input validation. Validate wire arguments here,
        # including aliases excluded from tools/list, before Pydantic can coerce them.
        tool = self._tool_manager.get_tool(name)
        if tool:
            error = next(
                Draft202012Validator(action_schema(name, tool.parameters)).iter_errors(arguments),
                None,
            )
            if error:
                from mcp.server.fastmcp.exceptions import ToolError

                raise ToolError(
                    "输入参数不符合工具 schema："
                    + (".".join(map(str, error.path)) or error.validator)
                )
        return await super().call_tool(name, arguments)


server = StrictMCP("google-media", log_level="WARNING")
server.add_tool(google_pixel)
server.add_tool(google_pixel_hd)
children = set()
Aspect = Literal["1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9"]
VOICES = {
    "Charon": "知性解说",
    "Zephyr": "明亮",
    "Puck": "轻快",
    "Kore": "坚定",
    "Fenrir": "激昂",
    "Leda": "年轻",
    "Orus": "坚定",
    "Aoede": "轻盈",
    "Callirrhoe": "随和",
    "Autonoe": "明亮",
    "Enceladus": "气声",
    "Iapetus": "清晰",
    "Umbriel": "随和",
    "Algieba": "流畅",
    "Despina": "流畅",
    "Erinome": "清晰",
    "Algenib": "沙哑",
    "Rasalgethi": "知性解说",
    "Laomedeia": "轻快",
    "Achernar": "柔和",
    "Alnilam": "坚定",
    "Schedar": "平稳",
    "Gacrux": "成熟",
    "Pulcherrima": "直接",
    "Achird": "友善",
    "Zubenelgenubi": "随性",
    "Vindemiatrix": "温柔",
    "Sadachbia": "活泼",
    "Sadaltager": "博学",
    "Sulafat": "温暖",
}


async def submit(kind, idempotency_key=None, **params):
    info, proc = await asyncio.to_thread(
        enqueue, kind, params, idempotency_key, lambda: destination(params.get("output_path"), kind)
    )

    async def reap():
        while proc.poll() is None:
            await asyncio.sleep(0.5)

    if proc is not None:
        child = asyncio.create_task(reap())
        children.add(child)
        child.add_done_callback(children.discard)
    return dict(
        info, next="用 google_media_task(task_id) 查询进度和最终 result.path。不要重复提交。"
    )


@server.tool()
async def google_image(
    prompt: str,
    reference_images: list[str] | None = None,
    aspect_ratio: Aspect = "1:1",
    image_name: str | None = None,
    output_path: str | None = None,
    plan_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict:
    """用 agy 生成图片，返回 task_id、status、request_hash、next。按序最多 3 张本机参考图；支持文件名/绝对路径。仅请求比例，不支持 size/model。角色 plan 参数原样传入；成功结果含实际尺寸、参考及输出 SHA-256。generate_image 为隐藏兼容别名。"""
    if not prompt.strip() or len(prompt) > 6000 or len(reference_images or []) > 3:
        raise ValueError("请提供 1 到 6000 字的描述和最多 3 张参考图。")
    if image_name is not None and (
        len(image_name) > 90 or not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+){0,2}", image_name)
    ):
        raise ValueError("ImageName 请使用 1 至 3 个小写英文单词或数字，用下划线连接，不含扩展名。")
    refs = [str(reference_path(p).resolve()) for p in (reference_images or [])]

    def hash_refs():
        from pathlib import Path

        if any(Path(path).stat().st_size > 20 * 1024**2 for path in refs):
            raise ValueError("单张参考图不能超过 20 MiB。")
        return [file_sha256(path) for path in refs]

    hashes = await asyncio.to_thread(hash_refs)
    target = destination(output_path, "image", check_available=False)
    if plan_id is not None:
        if image_name is not None:
            raise ValueError("计划请求不能另行指定 image_name。")
        binding.validate_submission(
            plan_id,
            {
                "prompt": prompt,
                "reference_images": refs,
                "aspect_ratio": aspect_ratio,
                "output_path": str(target) if target else None,
            },
            hashes,
        )
    # A bound plan is one successful dispatch identity even after completion.
    key = idempotency_key if plan_id is None else f"plan:{plan_id}"
    if plan_id is not None and idempotency_key is not None:
        raise ValueError("角色计划已自带幂等标识；不要附加 idempotency_key。")
    return await submit(
        "image",
        key,
        prompt=prompt,
        reference_images=refs,
        aspect_ratio=aspect_ratio,
        image_name=image_name,
        output_path=str(target) if target else None,
        plan_id=plan_id,
        reference_hashes=hashes,
    )


@server.tool()
async def generate_image(
    Prompt: str,
    ImageName: str,
    AspectRatio: Aspect = "1:1",
    ImagePaths: list[str] | None = None,
    OutputPath: str | None = None,
    idempotency_key: str | None = None,
) -> dict:
    """封装 agy 原生字段加 OutputPath。ImageName 形如 blue_whale。ImagePaths 按序最多 3 张。输入输出可用文件名或含文件名的绝对路径。与 google_image 任选其一。"""
    return await google_image(
        Prompt, ImagePaths, AspectRatio, ImageName, OutputPath, idempotency_key=idempotency_key
    )


@server.tool()
async def google_tts(
    text: str,
    style: str = "",
    voice: str | None = "Charon",
    output_path: str | None = None,
    allow_paid_fallback: Annotated[bool, Field(strict=True)] = ALLOW_PAID_FALLBACK,
    idempotency_key: str | None = None,
) -> dict:
    """Gemini TTS，返回任务 ID；先用 Google，计费档位未知。只有 allow_paid_fallback=true、Google 明确 429 且已配置 fal 才会付费转发。false 绝对禁用；省略使用 schema 所示本机默认。google_tts_charon 为隐藏兼容别名。"""
    if not text.strip() or len(text) > 4000 or len(style) > 300:
        raise ValueError("正文限 1 到 4000 字，风格描述限 300 字。")
    name = (voice or "").strip().casefold()
    if name in ("", "default", "默认", "默认音色"):
        name = "charon"
    chosen = next((v for v in VOICES if v.casefold() == name), None)
    if not chosen:
        raise ValueError("未识别音色，请调用 google_tts_voices 选择。未发送请求。")
    target = destination(output_path, "tts", check_available=False)
    return await submit(
        "tts",
        idempotency_key,
        text=text,
        style=style,
        voice=chosen,
        output_path=str(target) if target else None,
        allow_paid_fallback=allow_paid_fallback,
    )


@server.tool()
async def google_tts_charon(
    text: str,
    style: str = "",
    voice: str | None = "Charon",
    output_path: str | None = None,
    allow_paid_fallback: Annotated[bool, Field(strict=True)] = ALLOW_PAID_FALLBACK,
    idempotency_key: str | None = None,
) -> dict:
    """兼容 google_tts，默认 Charon。Google 明确超限时自动使用 fal.ai 付费余额。返回 task_id。"""
    return await google_tts(text, style, voice, output_path, allow_paid_fallback, idempotency_key)


@server.tool()
async def google_tts_voices() -> dict:
    """列出 30 个预置音色及风格，完全离线。"""
    return {"default": "Charon", "voices": VOICES}


@server.tool()
async def google_media_task(task_id: str, wait_seconds: int = 0) -> dict:
    """查询任务，成功时 result.path 是本地文件。可等 0 到 30 秒。运行中请勿重新提交。"""
    end = time.monotonic() + max(0, min(30, wait_seconds))
    while True:
        info = read_state(task_id)
        if info["status"] not in ACTIVE or time.monotonic() >= end:
            return info
        await asyncio.sleep(0.2)


@server.tool()
async def google_media_cancel(task_id: str) -> dict:
    """取消排队或运行中的本地任务。已发出的请求可能计入额度或费用。"""
    info = read_state(task_id)
    if info["status"] in ACTIVE:
        path = JOBS / (info["task_id"] + ".cancel")
        path.touch()
        for _ in range(10):
            await asyncio.sleep(0.1)
            info = read_state(task_id)
            if info["status"] != "cancelling":
                path.unlink(missing_ok=True)
                break
    return info


@server.tool()
async def google_media_tasks(
    limit: int = 10,
    task_id: str | None = None,
    idempotency_key: str | None = None,
    request_hash: str | None = None,
) -> dict:
    """列出最近任务或按 task_id、idempotency_key、request_hash 查询；不返回请求正文。"""

    def recent():
        import json

        expected = task_id
        if idempotency_key is not None:
            mapping = JOBS / "keys" / task_key(idempotency_key)
            if not mapping.is_file():
                return []
            mapped = json.loads(mapping.read_text())["task_id"]
            if expected is not None and read_state(expected)["task_id"] != mapped:
                return []
            expected = mapped
        records = [read_state(expected)] if expected else states()
        return sorted(
            (s for s in records if request_hash is None or s.get("request_hash") == request_hash),
            key=lambda s: s["created"],
            reverse=True,
        )[: max(1, min(50, limit))]

    return {"tasks": await asyncio.to_thread(recent)}


@server.tool()
async def google_media_status() -> dict:
    """查询 agy 订阅剩余比例、Google 和 fal.ai 语音配置，不查语音计费档位或余额。"""
    return await asyncio.to_thread(status)
