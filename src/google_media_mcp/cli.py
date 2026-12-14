"""Command-line entry point. Default mode serves JSON-RPC over stdio."""

import argparse
import getpass
import json
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from .config import AGY, BASE, FAL_KEY, INPUT, KEY, OUTPUT, PROXY, configured, initialize


def set_key(path: Path) -> None:
    if not sys.stdin.isatty():
        raise SystemExit("请在交互式终端中运行 set-key。")
    key = getpass.getpass("请输入专用 API Key，输入时不显示，回车确认覆盖，留空退出：").strip()
    if not key:
        return
    if not key.isascii() or not key.isprintable() or " " in key or len(key) > 4096:
        raise SystemExit("密钥格式无效，请输入原始值。")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as tmp:
        tmp.write(key)
    os.replace(tmp.name, path)
    print(f"已安全写入 {path}，文件权限 0600。")


def main() -> None:
    parser = argparse.ArgumentParser(description="Google Media MCP · 本机 stdio 服务")
    parser.add_argument("--version", action="version", version=version("google-media-mcp"))
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("doctor", help="本机配置检查，不发起网络请求")
    keys = commands.add_parser("set-key", help="交互式保存密钥；仅配置 fal 不启用付费回退")
    keys.add_argument("provider", choices=["google", "fal"])
    from . import pixel

    pixel.add_commands(commands)
    args = parser.parse_args()
    if args.command == "pixel":
        pixel.run(args, parser)
        return
    initialize()
    if args.command == "doctor":
        print(
            json.dumps(
                {
                    "data_dir": str(BASE),
                    "input_dir": str(INPUT),
                    "output_dir": str(OUTPUT),
                    "agy_executable": AGY.is_file() and os.access(AGY, os.X_OK),
                    "proxy_configured": bool(PROXY),
                    "google_key_configured": configured(KEY),
                    "paid_fallback_configured": configured(FAL_KEY),
                },
                indent=2,
            )
        )
    elif args.command == "set-key":
        if args.provider == "fal":
            print("仅在已授权回退且 Google 明确超限时，才向 fal.ai 发送正文、风格和音色并扣费。")
        set_key(FAL_KEY if args.provider == "fal" else KEY)
    else:
        from .server import server

        server.run(transport="stdio")
