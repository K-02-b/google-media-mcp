"""Exercise the installed package across actual stdio sessions without cloud calls."""

import asyncio
import json
import os
import shlex
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image

from google_media_mcp import binding, images, jobs, server


@pytest.mark.parametrize(
    ("voice", "expected"), [(None, "Charon"), ("", "Charon"), ("默认", "Charon"), ("koRE", "Kore")]
)
def test_voice_alias(monkeypatch, voice, expected):
    submit = AsyncMock(return_value={})
    monkeypatch.setattr(server, "submit", submit)
    asyncio.run(server.google_tts_charon("你好", voice=voice))
    submit.assert_awaited_once_with(
        "tts",
        None,
        text="你好",
        style="",
        voice=expected,
        output_path=None,
        allow_paid_fallback=server.ALLOW_PAID_FALLBACK,
    )


@asynccontextmanager
async def session(params):
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        yield client


async def call(client, name, **params):
    reply = await client.call_tool(name, params)
    assert not reply.isError, reply.content
    return json.loads(reply.content[0].text)


def test_skill_descriptions_are_brief():
    skills = Path(__file__).resolve().parents[1] / "skills"
    for name in ("google-image", "google-tts", "google-pixel-character"):
        _, metadata, _ = (skills / name / "SKILL.md").read_text(encoding="utf-8").split("---", 2)
        descriptions = [
            line.removeprefix("description:").strip()
            for line in metadata.splitlines()
            if line.startswith("description:")
        ]
        assert len(descriptions) == 1 and 0 < len(descriptions[0]) <= 75, name


async def exercise(params):
    async with session(params) as client:
        tools = (await client.list_tools()).tools
        assert all(tool.inputSchema["additionalProperties"] is False for tool in tools)
        for tool in tools:
            limit = (
                35
                if tool.name.startswith("google_media_") or tool.name == "google_tts_voices"
                else 75
            )
            assert tool.description and len(tool.description) <= limit, tool.name
        assert {item.name for item in tools} == {
            "google_image",
            "google_tts",
            "google_pixel",
            "google_pixel_hd",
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
            ("google_image", {"prompt": "x", "size": 1024}),
            ("google_image", {"prompt": "x", "model": "x"}),
            ("generate_image", {"Prompt": "x", "ImageName": "valid", "mode": "x"}),
            ("google_media_tasks", {"limit": "10"}),
            ("google_tts", {"text": "hello", "allow_paid_fallback": "false"}),
            ("google_tts_charon", {"text": "hello", "allow_paid_fallback": None}),
            ("google_tts_charon", {"text": "hello", "allow_paid_fallback": 1}),
            (
                "google_pixel_hd",
                {
                    "action": "assemble",
                    "project": "x",
                    "perspective": "iso8",
                    "size": 512,
                    "frame": 1,
                },
            ),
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
        second = await call(
            client, "generate_image", Prompt="second", ImageName="test", idempotency_key="key-1"
        )
        duplicate = await call(
            client, "google_image", prompt="second", image_name="test", idempotency_key="key-1"
        )
        assert duplicate["task_id"] == second["task_id"] and duplicate["reused"]
        assert (
            await client.call_tool(
                "google_image", {"prompt": "different", "idempotency_key": "key-1"}
            )
        ).isError
        matched = await call(
            client,
            "google_media_tasks",
            idempotency_key="key-1",
            request_hash=second["request_hash"],
        )
        assert [record["task_id"] for record in matched["tasks"]] == [second["task_id"]]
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
        assert (
            await call(
                client, "generate_image", Prompt="second", ImageName="test", idempotency_key="key-1"
            )
        )["status"] == "cancelled"


def test_stdio_reconnect_and_cancel(tmp_path, monkeypatch):
    if os.name == "nt":
        from mcp.os.win32 import utilities

        # Model a launcher that lets detached supervisors survive connection closure.
        # The SDK's optional kill-on-close job deliberately kills all descendants.
        monkeypatch.setattr(utilities, "_create_job_object", lambda: None)
    agy = fake_provider(tmp_path)
    env = {
        "HOME": str(tmp_path),
        "USERPROFILE": str(tmp_path),
        "GMM_DATA_DIR": str(tmp_path / "data"),
        "GMM_CONFIG_DIR": str(tmp_path / "keys"),
        "GMM_AGY_PATH": str(agy),
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-m", "google_media_mcp"], env=env
    )
    asyncio.run(exercise(params))


def fake_provider(tmp_path):
    fixture = Path(__file__).with_name("fake_agy.py")
    if os.name == "nt":
        agy = tmp_path / "fake agy.exe"
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(Path(__file__).with_name("fake_agy_launcher.ps1")),
                str(agy),
                sys.executable,
                str(fixture),
            ],
            check=True,
            timeout=30,
        )
    else:
        agy = tmp_path / "fake agy"
        agy.write_text(
            f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(fixture))} "$@"\n',
            encoding="utf-8",
        )
        agy.chmod(0o700)
    return agy


def test_stdio_complete_and_kill_provider_tree(tmp_path):
    profile = tmp_path / "中文 用户"
    profile.mkdir()
    agy = fake_provider(profile)
    env = {
        "HOME": str(profile),
        "USERPROFILE": str(profile),
        "GMM_DATA_DIR": str(profile / "数据"),
        "GMM_CONFIG_DIR": str(profile / "配置"),
        "GMM_AGY_PATH": str(agy),
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-m", "google_media_mcp"], env=env
    )
    refs = [profile / f"参考 图{i}.jpg" for i in (1, 2)]
    for path in refs:
        Image.new("RGB", (30, 30)).save(path)
    output = profile / "输出 文件" / "成品 图.png"

    async def run():
        async with session(params) as client:
            task = await call(
                client,
                "google_image",
                prompt="中文 绘图",
                reference_images=list(map(str, refs)),
                aspect_ratio="4:3",
                output_path=str(output),
            )
            state = await call(
                client, "google_media_task", task_id=task["task_id"], wait_seconds=20
            )
            assert state["status"] == "succeeded", state
            result = state["result"]
            assert result["references_verified"] and result["output_sha256"] == images.file_sha256(
                output
            )
            task = await call(client, "google_image", prompt="sleep")
            for _ in range(130):
                if (profile / "child-started.txt").is_file():
                    break
                await asyncio.sleep(0.05)
            else:
                pytest.fail("provider descendant never started")
            await call(client, "google_media_cancel", task_id=task["task_id"])
            state = await call(
                client, "google_media_task", task_id=task["task_id"], wait_seconds=10
            )
            assert state["status"] == "cancelled", state
            await asyncio.sleep(4.2)
            assert not (profile / "not-cancelled.txt").exists()

    asyncio.run(run())


def test_concurrent_submission_reuses_active_job(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS", tmp_path)
    count = []

    def spawn(kind, params, digest):
        count.append(params)
        state = dict(
            task_id=uuid.uuid4().hex, kind=kind, status="queued", created=0, request_hash=digest
        )
        jobs.write_state(tmp_path / f"{state['task_id']}.json", state)
        return state, object()

    monkeypatch.setattr(jobs, "spawn", spawn)
    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(
            pool.map(lambda n: jobs.enqueue("image", {"prompt": "same"}, str(n))[0], range(20))
        )
    assert len(count) == 1 and len({reply["task_id"] for reply in replies}) == 1


@pytest.mark.parametrize("mode", ["pixel", "hd"])
def test_bound_task_rejects_forgery_and_wrong_slot(tmp_path, monkeypatch, mode):
    monkeypatch.setattr(binding, "JOBS", tmp_path)
    monkeypatch.setattr(jobs, "JOBS", tmp_path)
    paths = [tmp_path / f"ref{i}.jpg" for i in (1, 2)]
    for i, path in enumerate(paths):
        Image.new("RGB", (64, 64), (i * 100, 0, 0)).save(path)
    raw = tmp_path / "output.png"
    Image.new("RGB", (512, 512)).save(raw)
    project = tmp_path / mode
    slot = "SE_01" if mode == "hd" else "SE"
    payload = dict(
        prompt="pilot",
        reference_images=list(map(str, paths)),
        aspect_ratio="1:1",
        output_path=str(raw),
    )
    plan = binding.issue(project, slot, payload)
    hashes = [images.file_sha256(path) for path in paths]
    binding.validate_submission(plan["plan_id"], payload, hashes)
    with pytest.raises(ValueError, match="不匹配"):
        binding.validate_submission(plan["plan_id"], payload, hashes[::-1])
    with pytest.raises(ValueError, match="已有不同计划"):
        binding.issue(project, slot, dict(payload, prompt="other"))
    staged, refs = images.stage_references(list(map(str, paths)), tmp_path, hashes)
    assert all(Path(p).suffix == ".png" for p in staged)
    assert all(record["source_sha256"] != record["staged_sha256"] for record in refs)
    task = uuid.uuid4().hex
    result = dict(
        task_id=task,
        plan_id=plan["plan_id"],
        path=str(raw),
        references_verified=True,
        reference_count=2,
        reference_hashes=refs,
        output_sha256=images.file_sha256(raw),
    )
    jobs.write_state(
        tmp_path / f"{task}.json",
        dict(task_id=task, status="succeeded", kind="image", created=0, result=result),
    )
    assert binding.bound_result(project, slot, task, supplied=result) == result
    with pytest.raises(ValueError, match="不一致"):
        binding.bound_result(project, slot, task, supplied=dict(result, path="/elsewhere"))
    with pytest.raises(ValueError, match="不匹配"):
        binding.bound_result(project, "SE_05" if mode == "hd" else "N", task)
    with pytest.raises(ValueError, match="不匹配"):
        binding.bound_result(tmp_path / "other", slot, task)
    raw.write_bytes(b"different")
    with pytest.raises(ValueError, match="证据不匹配"):
        binding.bound_result(project, slot, task)


def test_stdio_plan_and_same_store_cli_import(tmp_path, monkeypatch):
    upstream = os.environ.get("GMM_TEST_PIXEL_UPSTREAM")
    if not upstream:
        pytest.skip("integration needs pinned upstream")
    data = tmp_path / "data"
    monkeypatch.setenv("GMM_DATA_DIR", str(data))
    monkeypatch.setattr(jobs, "JOBS", data / "jobs")
    env = {"GMM_DATA_DIR": str(data), "GMM_ALLOW_PAID_FALLBACK": "true"}
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-m", "google_media_mcp"], env=env
    )
    ref = tmp_path / "character.png"
    Image.new("RGB", (64, 64), "red").save(ref)
    project = tmp_path / "project"

    async def replay():
        base = dict(project=str(project), perspective="iso8", direction="SE", frame=1)
        async with session(params) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert (
                tools["google_tts"].inputSchema["properties"]["allow_paid_fallback"]["default"]
                is True
            )
            plan = await call(
                client, "google_pixel_hd", action="plan", ref1=str(ref), upstream=upstream, **base
            )
            assert set(plan) == {
                "prompt",
                "reference_images",
                "aspect_ratio",
                "output_path",
                "plan_id",
            }
            assert (await client.call_tool("google_image", dict(plan, prompt="altered"))).isError
            # Mock only the persisted provider completion; dispatch and import use real stdio.
            result_path = Path(plan["output_path"])
            result_path.parent.mkdir(parents=True)
            Image.new("RGB", (512, 512), "blue").save(result_path)
            staged = tmp_path / "staged"
            staged.mkdir()
            _, refs = images.stage_references(plan["reference_images"], staged)
            task_id = uuid.uuid4().hex
            result = dict(
                task_id=task_id,
                plan_id=plan["plan_id"],
                path=str(result_path),
                width=512,
                height=512,
                aspect_ratio_matched=True,
                references_verified=True,
                reference_count=2,
                reference_hashes=refs,
                output_sha256=images.file_sha256(result_path),
            )
            jobs.write_state(
                data / "jobs" / f"{task_id}.json",
                dict(task_id=task_id, status="succeeded", kind="image", created=0, result=result),
            )
            wrong = dict(base, frame=5, action="import", task_id=task_id)
            assert (await client.call_tool("google_pixel_hd", wrong)).isError
            receipt = await call(
                client, "google_pixel_hd", action="import", task_id=task_id, **base
            )
            assert receipt["bindingVerified"] and receipt["taskId"] == task_id
            return task_id, receipt

    task_id, receipt = asyncio.run(replay())
    from test_pixel import cli

    assert (
        cli(
            "hd-import",
            "--project",
            project,
            "--perspective",
            "iso8",
            "--direction",
            "SE",
            "--frame",
            1,
            "--task-id",
            task_id,
        )
        == receipt
    )
