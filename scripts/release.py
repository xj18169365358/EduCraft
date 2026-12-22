"""Build the Windows distribution from explicitly selected project files."""

import argparse
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

from start import FRONTEND, ROOT, fingerprint, prepare_frontend, STATE


ENTRY_FILES = (".gitignore", "Start-EduCraft.cmd", "README.md", "LICENSE", "NOTICE.md", "CONTRIBUTING.md",
               "CHANGELOG.md", "requirements.in", "requirements.txt", "EduCraft-阶段0调研报告.md")
DIRS = ("educraft", "migrations", "scripts", "tests", "docs", ".github", "frontend/src", "frontend/dist")
FRONTEND_FILES = ("package.json", "package-lock.json", "index.html", "tsconfig.json", "vite.config.ts")


def project_files():
    yield from (ROOT / path for path in ENTRY_FILES)
    yield from (FRONTEND / path for path in FRONTEND_FILES)
    for folder in DIRS:
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts:
                yield path


def assemble(version: str, destination: Path) -> Path:
    STATE.mkdir(exist_ok=True)
    prepare_frontend()
    metadata = [FRONTEND / name for name in FRONTEND_FILES]
    inputs = [path for path in (FRONTEND / "src").rglob("*") if path.is_file()]
    build_signature = fingerprint([*metadata, *inputs])
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / f"EduCraft-{version}-windows.zip"
    checksums = archive.with_suffix(".zip.sha256")
    if archive.exists() or checksums.exists():
        raise FileExistsError("发布产物已存在，请选择新输出目录或新版本号。")
    tree = archive.stem
    with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=8) as package:
        for path in project_files():
            relative = path.relative_to(ROOT)
            if not path.resolve().is_relative_to(ROOT) or not path.is_file():
                raise ValueError(f"Cannot package {relative}")
            if relative.as_posix() != "frontend/dist/.educraft-build":
                package.write(path, f"{tree}/{relative.as_posix()}")
        package.writestr(f"{tree}/frontend/dist/.educraft-build", build_signature)
    with ZipFile(archive) as package:
        if package.testzip() is not None:
            raise ValueError("The resulting ZIP failed its integrity check")
    checksums.write_text(f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n", encoding="ascii")
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    args = parser.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+(?:-[a-z0-9.-]+)?", args.version):
        parser.error("请使用 v0.1.0 这样的版本号。")
    try:
        print(assemble(args.version, args.output.resolve()))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"打包失败。{error}\n")


if __name__ == "__main__":
    main()
