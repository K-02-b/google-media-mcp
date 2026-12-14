"""Offline agy executable fixture used by the stdio/worker integration tests."""

import base64
import json
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

from PIL import Image

args = sys.argv[1:]
if args[:1] == ["--base64"]:
    args = [base64.b64decode(arg).decode("utf-8") for arg in args[1:]]
assert args[:2] == ["--settings", '{"useG1Credits":false}']
if "usage" in args:
    groups = [
        {
            "buckets": [
                {"id": name, "remaining_fraction": 1} for name in ("gemini-weekly", "gemini-5h")
            ]
        }
    ]
    print(json.dumps({"status": "SUCCESS", "command": {"data": {"groups": groups}}}))
else:
    profile = Path.home()
    if "sleep" in args[-1] or "offline" in args[-1]:
        marker = profile / "not-cancelled.txt"
        command = "import pathlib,sys,time; time.sleep(4); pathlib.Path(sys.argv[1]).touch()"
        child = subprocess.Popen([sys.executable, "-c", command, str(marker)])
        (profile / "child-started.txt").write_text(str(child.pid), encoding="ascii")
        time.sleep(20)
        raise SystemExit(1)
    assert "中文" in args[-1] and "Set AspectRatio to 4:3" in args[-1]
    refs = json.loads(re.search(r"set ImagePaths to (\[[^\n]*?\])\.", args[-1])[1])
    assert len(refs) == 2 and all(Path(path).is_file() for path in refs)
    folder = profile / ".gemini" / "antigravity-cli" / "brain" / str(uuid.uuid4())
    logs = folder / ".system_generated" / "logs"
    logs.mkdir(parents=True)
    Image.new("RGB", (320, 240), "blue").save(folder / "中文 结果.png")
    (logs / "transcript.jsonl").write_text(
        json.dumps({"tool_calls": [{"name": "generate_image", "args": {"ImagePaths": refs}}]}),
        encoding="utf-8",
    )
    sys.stdout.buffer.write(
        (json.dumps({"status": "SUCCESS", "conversation_id": folder.name}) + "\n").encode()
    )
