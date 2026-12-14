"""Local plan and task records are the authority, not caller-supplied result JSON."""

import json
import re
import tempfile
from pathlib import Path

from .config import JOBS
from .images import file_sha256
from .jobs import identity, read_state


def issue(root, slot, payload):
    hashes = [file_sha256(path) for path in payload["reference_images"]]
    record = {"root": str(root), "slot": slot, "input_hash": identity(payload), "hashes": hashes}
    plan_id = identity(record)
    folder = JOBS / "plans"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    claim(folder / ("slot-" + identity([str(root), slot])), plan_id)
    claim(folder / plan_id, json.dumps(record))
    return dict(payload, plan_id=plan_id)


def claim(target, content):
    folder = target.parent
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        draft = Path(temp) / "plan"
        draft.write_text(content, encoding="utf-8")
        draft.chmod(0o600)
        try:
            target.hardlink_to(draft)
        except FileExistsError:
            if target.read_text(encoding="utf-8") != content:
                raise ValueError("此项目槽位已有不同计划，请使用原计划或新项目。") from None


def load(plan_id):
    if not isinstance(plan_id, str) or not re.fullmatch(r"[0-9a-f]{64}", plan_id):
        raise ValueError("没有可验证的本机计划；旧素材请用 --raw 导入。")
    target = JOBS / "plans" / plan_id
    if not target.is_file():
        raise ValueError("找不到本机计划；请确保 CLI 和 MCP 使用同一数据目录。")
    record = json.loads(target.read_text(encoding="utf-8"))
    if identity(record) != plan_id:
        raise ValueError("本机计划记录已改变。")
    return record


def validate_submission(plan_id, payload, source_hashes):
    record = load(plan_id)
    if identity(payload) != record["input_hash"] or source_hashes != record["hashes"]:
        raise ValueError("生图参数或有序参考图与本机计划不匹配，未排队。")


def bound_result(root, slot, task_id, supplied=None):
    if not isinstance(task_id, str):
        raise ValueError("缺少本机 task_id；旧素材请用 --raw 导入。")
    state = read_state(task_id)
    result = state.get("result", {})
    if state["status"] != "succeeded" or state["kind"] != "image" or not result:
        raise ValueError("此本机任务不是成功的图片任务。")
    if supplied is not None and supplied != result:
        raise ValueError("结果 JSON 与本机任务记录不一致。")
    plan = load(result.get("plan_id"))
    if plan["root"] != str(root) or plan["slot"] != slot:
        raise ValueError("任务与本项目、视角、方向或帧不匹配。")
    claim_path = JOBS / "plans" / ("slot-" + identity([str(root), slot]))
    if claim_path.read_text(encoding="utf-8") != result["plan_id"]:
        raise ValueError("任务不属于该槽位的计划。")
    records = result.get("reference_hashes", [])
    if (
        result.get("references_verified") is not True
        or result.get("reference_count") != 2
        or [r.get("source_sha256") for r in records] != plan["hashes"]
        or not all(re.fullmatch(r"[0-9a-f]{64}", r.get("staged_sha256", "")) for r in records)
        or result.get("task_id") != state["task_id"]
        or result.get("output_sha256") != file_sha256(result["path"])
    ):
        raise ValueError("结果原图或参考图证据不匹配。")
    return result
