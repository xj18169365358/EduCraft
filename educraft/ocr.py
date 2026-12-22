"""Local single-page OCR with the optional Windows Simplified Chinese language pack."""

from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
from threading import BoundedSemaphore

from PIL import Image, ImageOps

from .db import ROOT


MAX_IMAGE_BYTES = 6 * 1024 * 1024
_workers = BoundedSemaphore(2)


class OcrUnavailable(ValueError):
    pass


def recognize_page(content: bytes) -> str:
    if os.name != "nt":
        raise OcrUnavailable("本机不提供 Windows 中文识别。可以粘贴人工转录的文字。")
    if not _workers.acquire(blocking=False):
        raise OcrUnavailable("当前另有扫描页正在识别，请稍后再试。")
    try:
        return run_windows_ocr(content)
    finally:
        _workers.release()


def run_windows_ocr(content: bytes) -> str:
    try:
        with Image.open(BytesIO(content), formats=("PNG", "JPEG")) as source:
            if source.width * source.height > 20_000_000 or getattr(source, "n_frames", 1) != 1:
                raise OcrUnavailable("请选择不超过 2000 万像素的单页 PNG 或 JPEG。")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((2500, 2500), Image.Resampling.LANCZOS)
            prepared = BytesIO()
            image.save(prepared, format="PNG")
    except (OSError, Image.DecompressionBombError) as error:
        raise OcrUnavailable("无法读取扫描页。请选择清晰的 PNG 或 JPEG 单页图片。") from error

    powershell = (Path(os.environ.get("SystemRoot", r"C:\Windows"))
                  / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    script = (ROOT / "scripts" / "ocr_page.ps1").read_text(encoding="utf-8")
    try:
        result = subprocess.run(
            [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            input=prepared.getvalue(), capture_output=True, timeout=18,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise OcrUnavailable("本机未能完成识别。可以使用较小的扫描页或人工转录。") from error
    if result.returncode == 20:
        raise OcrUnavailable("Windows 未安装简体中文 OCR 语言包。可以粘贴人工转录的文字。")
    if result.returncode:
        raise OcrUnavailable("Windows 未能识别这一页。可以改用清晰图片或人工转录。")
    text = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    text = re.sub(r"(?<=[\u3400-\u9fff]) +(?=[\u3400-\u9fff])", "", text)
    if not text:
        raise OcrUnavailable("没有识别到文字，请使用清晰的正向扫描页。")
    return text[:12000]
