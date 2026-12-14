"""Package only project sources, docs, checks and the matching wheel."""

import hashlib
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
PREFIX = f"google-media-mcp-{VERSION}"
WHEEL = f"dist/google_media_mcp-{VERSION}-py3-none-any.whl"


def main() -> None:
    names = [
        ".gitignore",
        ".github/workflows/ci.yml",
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "LICENSE",
        "examples/codex.toml",
        "scripts/release.py",
        "scripts/install-windows.ps1",
        "tests/fake_agy.py",
        "tests/fake_agy_launcher.ps1",
        WHEEL,
    ]
    for pattern in [
        "src/google_media_mcp/*.py",
        "docs/*.md",
        "tests/test_*.py",
        "skills/*/SKILL.md",
        "skills/*/agents/openai.yaml",
    ]:
        names.extend(path.relative_to(ROOT).as_posix() for path in ROOT.glob(pattern))
    with ZipFile(ROOT / WHEEL) as wheel:
        for name in names:
            if name.startswith("src/") and wheel.read(name[4:]) != (ROOT / name).read_bytes():
                raise SystemExit(f"Stale wheel: {name}. Run uv build --wheel.")
    files = {}
    for name in sorted(names):
        path = ROOT / name
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise SystemExit(f"Unexpected path: {name}")
        files[name] = path.read_bytes()
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()
    ).encode()
    output = ROOT / "dist" / f"{PREFIX}.zip"
    with ZipFile(output, "w") as archive:
        for name, data in files.items():
            entry = ZipInfo(f"{PREFIX}/{name}")
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    print(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}")


if __name__ == "__main__":
    main()
