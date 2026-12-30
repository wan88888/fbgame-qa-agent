"""Local screenshot validation shared by repair packs and test overviews."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote

from scripts.testing.records import LINK, MIME, check, clean


def check_image(path):
    ext = path.suffix.lower()
    with path.open("rb") as f:
        head = f.read(12)
    valid = {
        "jpeg": head.startswith(b"\xff\xd8\xff"),
        "png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        "webp": head[:4] == b"RIFF" and head[8:] == b"WEBP",
    }
    check(valid[MIME[ext]], f"截图内容与扩展名不符 {path.name}")
    try:
        from PIL import Image
    except ImportError:
        if shutil.which("magick"):
            cmd = ["magick", "-regard-warnings", str(path), "null:"]
        elif shutil.which("sips"):
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "check.png"
                cmd = ["sips", "-s", "format", "png", str(path), "--out", str(dest)]
                check(
                    subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0
                    and dest.is_file(),
                    f"无法解码 {path.name}",
                )
                return
        else:
            raise ValueError("截图解码需要 Pillow、ImageMagick 或 macOS sips，请在可用环境下执行")
        check(
            subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0, f"无法解码 {path.name}"
        )
    else:
        try:
            with Image.open(path) as img:
                img.load()
        except (OSError, ValueError) as exc:
            raise ValueError(f"无法解码 {path.name}") from exc


def evidence_links(run, code, source):
    """Resolve only supported local images, with the same rules for both reports."""
    evidence = run.root / "Evidence"
    seen = set()
    for label, link in LINK.findall(source):
        rel = Path(unquote(link.strip("<>")))
        if rel.suffix.lower() not in MIME:
            check(
                rel.suffix.lower() not in (".gif", ".bmp", ".svg", ".heic", ".tif", ".tiff"),
                f"{code} 请用 PNG、JPEG 或 WebP 截图",
            )
            continue
        check(
            rel.parts[0] == "Evidence" and ".." not in rel.parts and not evidence.is_symlink(),
            f"{code} 截图必须位于本轮 Evidence/ 内",
        )
        path = run.root / rel
        check(path.resolve() == path and path.is_file(), f"{code} 截图不存在或为链接 {rel}")
        if path in seen:
            continue
        seen.add(path)
        check(
            re.fullmatch(r"[\w. -]+", path.name) and clean(path.name) == path.name,
            f"{code} 请用不含个人信息或特殊符号的文件名 {path.name}",
        )
        yield path, clean(label) or path.name
