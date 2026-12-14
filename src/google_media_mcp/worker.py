"""Single-use worker. The only stdout record is the final JSON result."""

import json
import sys
from pathlib import Path

from .config import initialize
from .images import image
from .speech import tts

if __name__ == "__main__":
    initialize()
    try:
        kind, params = json.load(sys.stdin.buffer)
        if kind not in ("tts", "image"):
            raise ValueError("未知任务类型。")
        result = image(**params, work=Path.cwd()) if kind == "image" else tts(**params)
        print(json.dumps({"result": result}))
    except ValueError as exc:
        print(json.dumps({"error": str(exc)[:250]}))
    except Exception:
        print(json.dumps({"error": "处理失败，请检查输入文件、代理或服务返回格式。"}))
