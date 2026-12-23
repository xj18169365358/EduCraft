import argparse
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import webbrowser


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
STATE = ROOT / ".runtime"
VENV = ROOT / ".venv"
PORTABLE = ROOT / ".python" / "python.exe"


def show_status(message, *, error=False):
    stream = sys.stderr if error else sys.stdout
    try:
        print(message, file=stream, flush=True)
    except UnicodeEncodeError:
        # Some Windows launchers redirect output to a legacy Western code page.
        stream.buffer.write((message + "\n").encode("utf-8"))
        stream.buffer.flush()


def fingerprint(files):
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def current(marker, value):
    return marker.is_file() and marker.read_text(encoding="utf-8") == value


def prepare_python():
    if PORTABLE.is_file() and Path(sys.executable).resolve() == PORTABLE.resolve():
        return PORTABLE
    import venv

    relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    python = VENV / relative
    if not python.is_file():
        show_status("正在创建 EduCraft 的 Python 环境…")
        venv.EnvBuilder(with_pip=True).create(VENV)
    marker = VENV / "educraft-requirements"
    lock = ROOT / "requirements.txt"
    digest = fingerprint([lock])
    if not current(marker, digest):
        show_status("正在安装后端依赖…")
        subprocess.run([python, "-m", "pip", "--disable-pip-version-check", "install", "-r", lock], check=True)
        marker.write_text(digest, encoding="utf-8")
    return python


def prepare_frontend():
    package = FRONTEND / "package.json"
    lock = FRONTEND / "package-lock.json"
    sources = [path for path in (FRONTEND / "src").rglob("*") if path.is_file()]
    build_hash = fingerprint([*sources, package, lock, FRONTEND / "index.html",
                              FRONTEND / "vite.config.ts", FRONTEND / "tsconfig.json"])
    build_marker = STATE / "frontend-build"
    bundled_marker = FRONTEND / "dist" / ".educraft-build"
    if (FRONTEND / "dist" / "index.html").is_file() and (current(build_marker, build_hash) or current(bundled_marker, build_hash)):
        return

    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("首次构建界面需要 Node.js 24 LTS（含 npm）。安装后请重新打开启动文件。")
    dependency_hash = fingerprint([package, lock])
    npm_marker = FRONTEND / "node_modules" / "educraft-dependencies"
    if not current(npm_marker, dependency_hash):
        show_status("正在安装界面依赖…")
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=FRONTEND, check=True)
        npm_marker.write_text(dependency_hash, encoding="utf-8")
    show_status("正在构建工作台界面…")
    subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)
    build_marker.write_text(build_hash, encoding="utf-8")


def workbench_ready(port, *, default_only=False):
    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        if response.status != 200 or (default_only and response.getheader("X-EduCraft-Workspace") != "default"):
            return False
        return json.loads(response.read(512)) == {"service": "educraft", "status": "ready"}
    except (OSError, HTTPException, ValueError):
        return False
    finally:
        connection.close()


def run_server(python, port, data_dir, open_browser):
    address = f"http://127.0.0.1:{port}"
    command = [python, "-m", "educraft.server", "--port", str(port)]
    if data_dir:
        command += ["--data-dir", str(data_dir.resolve())]
    child = subprocess.Popen(command, cwd=ROOT)
    try:
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline and child.poll() is None:
            if workbench_ready(port):
                show_status(f"EduCraft 已启动。浏览器地址 {address}，按 Ctrl+C 停止。")
                if open_browser:
                    webbrowser.open(address)
                return child.wait()
            time.sleep(0.15)
        raise RuntimeError("工作台未能启动。请查看窗口里的错误信息。")
    except KeyboardInterrupt:
        return 0
    finally:
        if child.poll() is None:
            # Ctrl+C also reaches the worker in the console. Allow its shutdown hooks to finish.
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait()


def main():
    parser = argparse.ArgumentParser(description="Start EduCraft on this computer")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 13):
        raise RuntimeError("请安装 Python 3.13，再运行 Start-EduCraft.cmd。")
    if not 1024 <= args.port <= 65535:
        raise RuntimeError("端口号必须处于 1024 到 65535 之间。")
    with socket.socket() as probe:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError:
            address = f"http://127.0.0.1:{args.port}"
            if not args.data_dir and not args.no_browser and workbench_ready(args.port, default_only=True):
                show_status(f"EduCraft 已在运行，正在打开 {address}")
                if webbrowser.open(address):
                    return 0
                raise RuntimeError(f"请在浏览器地址栏输入 {address}。") from None
            raise RuntimeError(f"端口 {args.port} 已被占用。请检查原有启动窗口，或用 --port 指定其他端口。") from None
    STATE.mkdir(exist_ok=True)
    python = prepare_python()
    prepare_frontend()
    return run_server(python, args.port, args.data_dir, not args.no_browser)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        show_status(f"无法启动 EduCraft。{error}", error=True)
        raise SystemExit(1) from None
