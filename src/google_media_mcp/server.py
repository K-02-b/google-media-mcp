"""FastMCP stdio tools for image, speech and job management."""

import asyncio
import re
import time
from typing import Literal

from mcp.server.fastmcp import FastMCP

from .config import INPUT, JOBS, KEY, OUTPUT, configured
from .images import quotas
from .jobs import ACTIVE, enqueue, read_state
from .paths import destination, reference_path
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
        "tts_fallback": "fal.ai on confirmed HTTP 429 only" if fal else "disabled",
    }
    try:
        info["agy_remaining_fraction"] = quotas()
    except (OSError, ValueError, KeyError, TypeError):
        info["agy_error"] = "未能查询 agy 额度，已暂停生图。"
    return info


server = FastMCP("google-media", log_level="WARNING")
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


async def submit(kind, **params):
    info, proc = await asyncio.to_thread(enqueue, kind, params)

    async def reap():
        while proc.poll() is None:
            await asyncio.sleep(0.5)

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
) -> dict:
    """用 agy 生成或编辑图片，返回 task_id。reference_images 按序最多 3 张。输入和 output_path 可以是文件名或含文件名的本机绝对路径（PNG/JPEG/WebP）。image_name 仅为内部短名。用 google_media_task 查询结果。"""
    if not prompt.strip() or len(prompt) > 6000 or len(reference_images or []) > 3:
        raise ValueError("请提供 1 到 6000 字的描述和最多 3 张参考图。")
    if image_name is not None and (
        len(image_name) > 90 or not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+){0,2}", image_name)
    ):
        raise ValueError("ImageName 请使用 1 至 3 个小写英文单词或数字，用下划线连接，不含扩展名。")
    refs = [str(reference_path(p)) for p in (reference_images or [])]
    target = destination(output_path, "image")
    return await submit(
        "image",
        prompt=prompt,
        reference_images=refs,
        aspect_ratio=aspect_ratio,
        image_name=image_name,
        output_path=str(target) if target else None,
    )


@server.tool()
async def generate_image(
    Prompt: str,
    ImageName: str,
    AspectRatio: Aspect = "1:1",
    ImagePaths: list[str] | None = None,
    OutputPath: str | None = None,
) -> dict:
    """封装 agy 原生字段加 OutputPath。ImageName 形如 blue_whale。ImagePaths 按序最多 3 张。输入输出可用文件名或含文件名的绝对路径。与 google_image 任选其一。"""
    return await google_image(Prompt, ImagePaths, AspectRatio, ImageName, OutputPath)


@server.tool()
async def google_tts(
    text: str, style: str = "", voice: str | None = "Charon", output_path: str | None = None
) -> dict:
    """Gemini TTS，默认 Charon。output_path 接受 .wav 文件名或完整路径含文件名。Google 明确超限且已配置 fal 时会将正文、风格和音色交给 fal.ai 扣费。用 google_media_task 查结果。"""
    if not text.strip() or len(text) > 4000 or len(style) > 300:
        raise ValueError("正文限 1 到 4000 字，风格描述限 300 字。")
    name = (voice or "").strip().casefold()
    if name in ("", "default", "默认", "默认音色"):
        name = "charon"
    chosen = next((v for v in VOICES if v.casefold() == name), None)
    if not chosen:
        raise ValueError("未识别音色，请调用 google_tts_voices 选择。未发送请求。")
    target = destination(output_path, "tts")
    return await submit(
        "tts", text=text, style=style, voice=chosen, output_path=str(target) if target else None
    )


@server.tool()
async def google_tts_charon(
    text: str, style: str = "", voice: str | None = "Charon", output_path: str | None = None
) -> dict:
    """兼容 google_tts，默认 Charon。Google 明确超限时自动使用 fal.ai 付费余额。返回 task_id。"""
    return await google_tts(text, style, voice, output_path)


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
async def google_media_tasks(limit: int = 10) -> dict:
    """列出最近媒体任务，可找回先前会话的 ID、状态及产物路径。"""

    def recent():
        paths = sorted(JOBS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [read_state(p.stem) for p in paths[: max(1, min(50, limit))]]

    return {"tasks": await asyncio.to_thread(recent)}


@server.tool()
async def google_media_status() -> dict:
    """查询 agy 订阅剩余比例、Google 和 fal.ai 语音配置，不查语音计费档位或余额。"""
    return await asyncio.to_thread(status)
