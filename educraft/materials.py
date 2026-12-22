"""Extract a short private excerpt without retaining the uploaded document."""

from io import BytesIO
import json
import os
import site
import subprocess
import sys
from zipfile import ZipFile


MAX_UPLOAD = 6 * 1024 * 1024
EXCERPT_LENGTH = 4000
SUPPORTED = {".txt", ".docx", ".pdf"}


def extract(kind: str, raw: bytes, *, allow_empty: bool = False) -> str:
    if not raw or len(raw) > MAX_UPLOAD:
        raise ValueError("请选择不超过 6 MB 的资料文件。")
    if kind == ".txt":
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                value = raw.decode(encoding)
            except UnicodeDecodeError:
                continue
            if "\x00" not in value and value.strip():
                return value.strip()[:EXCERPT_LENGTH]
        raise ValueError("文本文件需使用 UTF-8 或 GB18030 编码。")
    if kind == ".docx":
        from docx import Document

        with ZipFile(BytesIO(raw)) as bundle:
            entries = bundle.infolist()
            if (len(entries) > 1_500 or sum(item.file_size for item in entries) > 18 * 1024**2
                    or any(item.flag_bits & 1 for item in entries)):
                raise ValueError("Word 文件过大或已加密。")
            names = set(bundle.namelist())
            if "word/document.xml" not in names or "word/vbaProject.bin" in names:
                raise ValueError("请选择普通的 .docx 文件。")
        document = Document(BytesIO(raw))
        parts = [paragraph.text for paragraph in document.paragraphs]
        parts.extend(" ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows)
    elif kind == ".pdf" and raw.startswith(b"%PDF-"):
        from pypdf import PdfReader

        document = PdfReader(BytesIO(raw))
        if document.is_encrypted or len(document.pages) > 80:
            raise ValueError("请选择未加密且不超过 80 页的 PDF。")
        parts = [page.extract_text() for page in document.pages[:6]]
    else:
        raise ValueError("此文件类型无法读取。")
    excerpt = "\n".join(part.strip() for part in parts if part and part.strip())[:EXCERPT_LENGTH]
    if not excerpt and not allow_empty:
        raise ValueError("没有可提取的正文。扫描件可先对照原页转录必要段落。")
    return excerpt


def parse_material(kind: str, data: bytes, *, allow_empty: bool = False) -> dict:
    from .db import ROOT

    python = sys.executable
    env = os.environ.copy()
    if os.name == "nt":
        # Launch the real interpreter so a timeout also stops parsing on Windows venvs.
        python = sys._base_executable
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT), *site.getsitepackages()])
    command = [python, "-s", "-m", "educraft.materials", kind]
    if allow_empty:
        command.append("allow-empty")
    try:
        result = subprocess.run(command, cwd=ROOT, env=env, input=data, capture_output=True, timeout=12, check=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return {"error": "资料读取未完成。请使用更小的文件或粘贴必要的纯文本节选。"}


if __name__ == "__main__":
    try:
        result = {"text": extract(sys.argv[1], sys.stdin.buffer.read(MAX_UPLOAD + 1),
                                  allow_empty=sys.argv[2:] == ["allow-empty"])}
    except ValueError as error:
        result = {"error": str(error)}
    except Exception:
        result = {"error": "无法读取这份资料。请确认文件未损坏，或改用纯文本节选。"}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode())
