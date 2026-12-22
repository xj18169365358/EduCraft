"""Build the Windows distribution from explicitly selected project files."""

import argparse
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path, PurePosixPath
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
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


def embedded_python(upstream: Path, expected_hash: str, runtime: Path):
    digest = sha256(upstream.read_bytes()).hexdigest()
    if digest != expected_hash.lower():
        raise ValueError("官方嵌入式 Python 压缩包的 SHA-256 与指定值不一致。")
    with ZipFile(upstream) as package:
        for member in package.infolist():
            name = PurePosixPath(member.filename)
            if member.is_dir() or len(name.parts) != 1 or not re.fullmatch(r"[A-Za-z0-9._-]+", name.name) or name.name in (".", ".."):
                raise ValueError("嵌入式 Python 压缩包含有无法识别的路径。")
            (runtime / name.name).write_bytes(package.read(member))
    python = runtime / "python.exe"
    if not all((runtime / name).is_file() for name in ("python.exe", "python313.dll", "python313.zip", "LICENSE.txt")):
        raise ValueError("请选择官方 Windows x64 Python 3.13 嵌入式 ZIP。")
    (runtime / "python313._pth").write_text("python313.zip\n.\n..\nLib/site-packages\n", encoding="utf-8")
    subprocess.run([sys.executable, "-m", "pip", "--disable-pip-version-check", "install",
                    "--only-binary=:all:", "--no-compile", "--target", runtime / "Lib" / "site-packages",
                    "-r", ROOT / "requirements.txt"], check=True)
    subprocess.run([python, "-c", "import alembic, fastapi, PIL, pypdf, reportlab, sqlalchemy, uvicorn, sys, platform; "
                                   "assert sys.version_info[:2] == (3, 13) and platform.machine().upper() == 'AMD64'"], check=True)
    (runtime / "UPSTREAM-SHA256.txt").write_text(f"{digest}  {upstream.name}\n", encoding="ascii")


def assemble(version: str, destination: Path, *, runtime_archive: Path | None = None, runtime_hash: str = "") -> Path:
    STATE.mkdir(exist_ok=True)
    prepare_frontend()
    metadata = [FRONTEND / name for name in FRONTEND_FILES]
    inputs = [path for path in (FRONTEND / "src").rglob("*") if path.is_file()]
    build_signature = fingerprint([*metadata, *inputs])
    destination.mkdir(parents=True, exist_ok=True)
    edition = "windows-portable-x64" if runtime_archive else "windows"
    archive = destination / f"EduCraft-{version}-{edition}.zip"
    checksums = archive.with_suffix(".zip.sha256")
    if archive.exists() or checksums.exists():
        raise FileExistsError("发布产物已存在，请选择新输出目录或新版本号。")
    tree = archive.stem
    staging = TemporaryDirectory(prefix="portable-python-", dir=STATE) if runtime_archive else nullcontext()
    with staging as runtime_path:
        if runtime_archive:
            runtime = Path(runtime_path)
            embedded_python(runtime_archive, runtime_hash, runtime)
        with ZipFile(archive, "x", compression=ZIP_DEFLATED, compresslevel=8) as package:
            for path in project_files():
                relative = path.relative_to(ROOT)
                if not path.resolve().is_relative_to(ROOT) or not path.is_file():
                    raise ValueError(f"Cannot package {relative}")
                if relative.as_posix() != "frontend/dist/.educraft-build":
                    package.write(path, f"{tree}/{relative.as_posix()}")
            package.writestr(f"{tree}/frontend/dist/.educraft-build", build_signature)
            if runtime_archive:
                for path in sorted(runtime.rglob("*")):
                    if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts and path.suffix not in (".pyc", ".pyo"):
                        package.write(path, f"{tree}/.python/{path.relative_to(runtime).as_posix()}")
    with ZipFile(archive) as package:
        if package.testzip() is not None:
            raise ValueError("The resulting ZIP failed its integrity check")
    checksums.write_text(f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n", encoding="ascii")
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument("--embed-python", type=Path, help="the official Windows x64 Python 3.13 embedded ZIP")
    parser.add_argument("--runtime-sha256", default="", help="expected SHA-256 of the embedded ZIP")
    args = parser.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+(?:-[a-z0-9.-]+)?", args.version):
        parser.error("请使用 v0.1.0 这样的版本号。")
    if args.embed_python and (platform.system() != "Windows" or platform.machine().upper() != "AMD64"
                              or sys.version_info[:2] != (3, 13) or not re.fullmatch(r"[0-9a-fA-F]{64}", args.runtime_sha256)):
        parser.error("便携包构建需要 Windows x64、Python 3.13 和嵌入式 ZIP 的 SHA-256。")
    try:
        print(assemble(args.version, args.output.resolve(), runtime_archive=args.embed_python, runtime_hash=args.runtime_sha256))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"打包失败。{error}\n")


if __name__ == "__main__":
    main()
