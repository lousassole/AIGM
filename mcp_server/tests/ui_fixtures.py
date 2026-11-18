"""Shared helpers for UI tests: a temporary project seeded from the bundled starter content."""
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
BUNDLE = SERVER_DIR.parent / "godot_project"
sys.path.insert(0, str(SERVER_DIR))
import ui_assets as assets  # noqa: E402
import ui_blueprints as ui  # noqa: E402


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def png(width=16, height=16, extra_before_idat: bytes = b"", trailing: bytes = b"", seed=0) -> bytes:
    raw = b"".join(b"\x00" + b"".join(bytes([(x + seed) % 256, y % 256, 90, 255]) for x in range(width)) for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + extra_before_idat + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"") + trailing)


def apng() -> bytes:
    return png(extra_before_idat=chunk(b"acTL", struct.pack(">II", 2, 0)))


def gif() -> bytes:
    return b"GIF89a" + struct.pack("<HH", 8, 8) + b"\x80\x00\x00" + b"\x00" * 6 + b";"


def _pillow(fmt: str, width: int, height: int, seed: int = 0, **kw) -> bytes:
    import io
    from PIL import Image
    img = Image.new("RGB", (width, height))
    img.putdata([((x * 16 + seed) % 256, (y * 16) % 256, 90) for y in range(height) for x in range(width)])
    out = io.BytesIO()
    img.save(out, fmt, **kw)
    return out.getvalue()


def webp_lossless(width=16, height=16) -> bytes:
    return _pillow("WEBP", width, height, lossless=True)


def webp_animated() -> bytes:
    vp8x = bytes([0x02, 0, 0, 0]) + (15).to_bytes(3, "little") + (15).to_bytes(3, "little")
    inner = b"WEBP" + b"VP8X" + struct.pack("<I", len(vp8x)) + vp8x
    return b"RIFF" + struct.pack("<I", len(inner)) + inner


def jpeg(width=16, height=16) -> bytes:
    return _pillow("JPEG", width, height, quality=90)


class Project:
    """Temporary project root with the starter UI content and assets copied in."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(BUNDLE / "content" / "ui", self.root / "content" / "ui")
        shutil.copytree(BUNDLE / "assets" / "ui", self.root / "assets" / "ui")
        (self.root / "generated_resources" / "creative_services" / "incoming").mkdir(parents=True)

    def incoming(self, name: str, data: bytes) -> str:
        (self.root / "generated_resources" / "creative_services" / "incoming" / name).write_bytes(data)
        return name

    def register(self, asset_id="ui.icon.test", kind="icon", name="test.png", data=None, **kw):
        self.incoming(name, data if data is not None else png())
        kw.setdefault("license", {"type": "original", "holder": "Test Studio"})
        kw.setdefault("provenance", {"origin": "created", "creator": "tester"})
        kw.setdefault("style_tags", ["placeholder"])
        return assets.register_asset(self.root, asset_id, kind, name, **kw)

    def approve(self, asset_id="ui.icon.test", **kw):
        return assets.review_asset(self.root, asset_id, "approve", "ok", reviewed_by_gm=True, **kw)

    def cleanup(self):
        self.tmp.cleanup()
