"""Exercise the installed package across actual stdio sessions without cloud calls."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from google_media_mcp import server


@pytest.mark.parametrize(
    ("voice", "expected"), [(None, "Charon"), ("", "Charon"), ("默认", "Charon"), ("koRE", "Kore")]
)
def test_voice_alias(monkeypatch, voice, expected):
    submit = AsyncMock(return_value={})
    monkeypatch.setattr(server, "submit", submit)
    asyncio.run(server.google_tts_charon("你好", voice=voice))
    submit.assert_awaited_once_with("tts", text="你好", style="", voice=expected, output_path=None)


@asynccontextmanager
async def session(params):
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        yield client


async def call(client, name, **params):
    reply = await client.call_tool(name, params)
    assert not reply.isError, reply.content
    return json.loads(reply.content[0].text)


async def exercise(params):
    async with session(params) as client:
        assert {item.name for item in (await client.list_tools()).tools} == {
            "generate_image",
            "google_image",
            "google_tts",
            "google_tts_charon",
            "google_tts_voices",
            "google_media_status",
            "google_media_tasks",
            "google_media_cancel",
            "google_media_task",
        }
        assert len((await call(client, "google_tts_voices"))["voices"]) == 30
        for tool, kwargs in [
            ("google_image", {"prompt": "x", "aspect_ratio": "7:1"}),
            ("generate_image", {"Prompt": "x", "ImageName": "../x"}),
            ("google_tts", {"text": "hello", "voice": "invalid"}),
        ]:
            assert (await client.call_tool(tool, kwargs)).isError
        first = await call(client, "google_image", prompt="offline")
        for _ in range(50):
            if (await call(client, "google_media_task", task_id=first["task_id"]))[
                "status"
            ] == "running":
                break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("image worker never started")

    async with session(params) as client:
        second = await call(client, "generate_image", Prompt="second", ImageName="test")
        voice = await call(client, "google_tts", text="local check")
        result = await call(client, "google_media_task", task_id=voice["task_id"], wait_seconds=5)
        assert result["status"] == "failed" and "语音未启用" in result["error"]
        states = {
            t["task_id"]: t["status"] for t in (await call(client, "google_media_tasks"))["tasks"]
        }
        assert states[first["task_id"]] == "running" and states[second["task_id"]] == "queued"
        for job in (second, first):
            assert (await call(client, "google_media_cancel", task_id=job["task_id"]))[
                "status"
            ] == "cancelled"


def test_stdio_reconnect_and_cancel(tmp_path):
    agy = tmp_path / "fake-agy"
    agy.write_text("#!/bin/sh\nexec sleep 20\n")
    agy.chmod(0o700)
    env = {
        "HOME": str(tmp_path),
        "GMM_DATA_DIR": str(tmp_path / "data"),
        "GMM_CONFIG_DIR": str(tmp_path / "keys"),
        "GMM_AGY_PATH": str(agy),
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-m", "google_media_mcp"], env=env
    )
    asyncio.run(exercise(params))
