"""Detached job supervision, one cross-process lock per media type."""

import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import suppress

from .config import BASE, JOBS, initialize

ACTIVE = ("queued", "running")
PENDING = (*ACTIVE, "cancelling")


def write_state(path, info):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False))
    tmp.replace(path)


def read_state(task_id):
    path = JOBS / (uuid.UUID(task_id).hex + ".json")
    if not path.is_file():
        raise ValueError("找不到该任务。")
    info = json.loads(path.read_text())
    if info["status"] in ACTIVE:
        if time.time() - path.stat().st_mtime > 20:
            info.update(status="interrupted", error="任务进程已中断，重试前先检查产物。")
        elif path.with_suffix(".cancel").exists():
            info.update(status="cancelling")
    info["elapsed_seconds"] = round(max(0, info.get("finished", time.time()) - info["created"]), 2)
    return info


def identity(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def task_key(value):
    if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", value):
        raise ValueError("idempotency_key 须为 1–128 位 ASCII 字母、数字或 ._:-；不要填入密钥。")
    return identity(value)


def states():
    for path in JOBS.glob("*.json"):
        try:
            yield read_state(path.stem)
        except (OSError, ValueError, KeyError):
            continue


def enqueue(kind, params, idempotency_key=None, validate=None):
    digest = identity([kind, params])
    key = task_key(idempotency_key) if idempotency_key is not None else None
    with (JOBS / "enqueue.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Key mappings are separate from worker-owned state to avoid lost writes.
        mapping = JOBS / "keys" / key if key else None
        if mapping and mapping.exists():
            previous = json.loads(mapping.read_text())
            if previous["request_hash"] != digest:
                raise ValueError("idempotency_key 已用于不同请求。")
            return dict(read_state(previous["task_id"]), reused=True), None
        state = next(
            (s for s in states() if s.get("request_hash") == digest and s["status"] in PENDING),
            None,
        )
        if state is None:
            if validate:
                validate()
            state, proc = spawn(kind, params, digest)
        else:
            state, proc = dict(state, reused=True), None
        if mapping:
            mapping.parent.mkdir(mode=0o700, exist_ok=True)
            # Separate suffix avoids the task listing and keeps the caller's key private.
            write_state(mapping, {"request_hash": digest, "task_id": state["task_id"]})
        return state, proc


def spawn(kind, params, digest):
    task_id = uuid.uuid4().hex
    path = JOBS / (task_id + ".json")
    info = dict(
        task_id=task_id, kind=kind, status="queued", created=time.time(), request_hash=digest
    )
    write_state(path, info)
    try:
        with tempfile.TemporaryFile(dir=JOBS) as data:
            data.write(json.dumps(params, ensure_ascii=False).encode())
            data.seek(0)
            proc = subprocess.Popen(
                [sys.executable, "-I", "-m", "google_media_mcp.jobs", task_id],
                cwd=BASE,
                start_new_session=True,
                stdin=data,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return info, proc


def supervise(task_id):
    path = JOBS / (uuid.UUID(task_id).hex + ".json")
    stop = path.with_suffix(".cancel")
    info = json.loads(path.read_text())
    kind = info["kind"]

    def cancelled():
        if stop.exists():
            raise InterruptedError()
        if time.time() - path.stat().st_mtime > 4:
            path.touch()

    try:
        params = json.load(sys.stdin)
        with (
            (JOBS / (kind + ".lock")).open("a") as lock,
            tempfile.TemporaryDirectory(dir=BASE) as work,
        ):
            while True:
                cancelled()
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(0.15)
            cancelled()
            info.update(status="running", started=time.time())
            write_state(path, info)
            deadline = time.monotonic() + (365 if kind == "image" else 310)
            proc = subprocess.Popen(
                [sys.executable, "-I", "-m", "google_media_mcp.worker"],
                cwd=work,
                start_new_session=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            payload = json.dumps([kind, params]).encode()
            try:
                while True:
                    cancelled()
                    if time.monotonic() >= deadline:
                        raise TimeoutError()
                    try:
                        raw, _ = proc.communicate(payload, timeout=0.15)
                        break
                    except subprocess.TimeoutExpired:
                        payload = None
            finally:
                if proc.poll() is None:
                    with suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            data = json.loads(raw)
            if "result" in data:
                data["result"]["task_id"] = task_id
            info.update(status="succeeded" if "result" in data else "failed", **data)
    except InterruptedError:
        info.update(status="cancelled")
        if "started" in info:
            info["notice"] = "已停止本地任务，已发出的请求仍可能计入额度或费用。"
    except TimeoutError:
        info.update(status="failed", error="任务超时，已停止本地执行。")
    except Exception:
        info.update(status="failed", error="后台进程异常退出，请检查本机服务。")
    finally:
        info["finished"] = time.time()
        write_state(path, info)
        stop.unlink(missing_ok=True)


if __name__ == "__main__":
    initialize()
    supervise(sys.argv[1])
