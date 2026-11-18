"""Perceptual image hashes for the asset denylist.

dHash: shrink to 9x8 grayscale and record whether each pixel is brighter than its right neighbour,
giving 64 bits. Re-encoding, rescaling, mild colour or brightness shifts, and small edits change
only a few bits, so a Hamming distance at or under tuning.current("assets.near_distance") marks a near-duplicate.
Mirrored copies are caught by also hashing the mirror.

Rotations and crops: a denied image is also hashed at 90, 180, and 270 degrees and at eight crops
(center 90/80/70 percent, four corner 80 percent crops), so a rotated or cropped copy still matches.
A candidate is also hashed at center crops of 90 and 80 percent, which catches an added frame or
border. Variant matches use the stricter tuning.current("assets.variant_distance") because they compare more pairs.
Heavy edits, collages, and crops below 70 percent are not caught. Images with almost no detail
hash to near-constant values, so they get exact matching only.
"""
from __future__ import annotations

import io

from PIL import Image, UnidentifiedImageError
import tuning



class ImageDecodeError(ValueError):
    pass


def decode(data: bytes) -> Image.Image:
    """Fully decode an image. Raises ImageDecodeError for anything Pillow cannot render."""
    Image.MAX_IMAGE_PIXELS = tuning.current("assets.max_pixels")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ImageDecodeError(f"image does not decode: {exc}") from exc
    return img


def _gray(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        backdrop = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
        img = Image.alpha_composite(backdrop, rgba)
    return img.convert("L")


def _bits(gray: Image.Image) -> int:
    small = gray.resize((9, 8), Image.Resampling.LANCZOS)
    px = small.tobytes()  # mode L: one byte per pixel
    value = 0
    for row in range(8):
        for col in range(8):
            value = (value << 1) | (1 if px[row * 9 + col] > px[row * 9 + col + 1] else 0)
    return value


def _detailed(value: int) -> bool:
    return tuning.current("assets.min_detail_bits") <= bin(value).count("1") <= 64 - tuning.current("assets.min_detail_bits")


def _crop(img: Image.Image, fraction: float, corner: tuple[int, int] | None = None) -> Image.Image:
    w, h = img.size
    cw, ch = max(9, int(w * fraction)), max(8, int(h * fraction))
    if corner is None:
        x, y = (w - cw) // 2, (h - ch) // 2
    else:
        x, y = corner[0] * (w - cw), corner[1] * (h - ch)
    return img.crop((x, y, x + cw, y + ch))


def dhash(img: Image.Image) -> dict:
    """Return {"hash", "mirror", "detailed", "probes"}. Probes are center-crop hashes for frame detection."""
    gray = _gray(img)
    h = _bits(gray)
    m = _bits(gray.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
    probes = [f"{v:016x}" for v in (_bits(_crop(gray, f)) for f in (0.9, 0.8)) if _detailed(v)]
    return {"hash": f"{h:016x}", "mirror": f"{m:016x}", "detailed": _detailed(h), "probes": probes}


def denial_hashes(img: Image.Image) -> list[str]:
    """Hashes stored when an image is denied: rotations times crops, original first, detailed only."""
    gray = _gray(img)
    out: list[str] = []
    for angle in (0, 90, 180, 270):
        turned = gray.rotate(angle, expand=True) if angle else gray
        crops = [turned] + [_crop(turned, f) for f in (0.9, 0.8, 0.7)] + \
                [_crop(turned, 0.8, c) for c in ((0, 0), (1, 0), (0, 1), (1, 1))]
        for crop in crops:
            v = _bits(crop)
            if _detailed(v) and f"{v:016x}" not in out:
                out.append(f"{v:016x}")
    return out


def distance(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def nearest(candidate: dict, denied: dict[str, dict]) -> tuple[str, int] | None:
    """Closest denied hash that matches the candidate, or None.
    Original against original allows tuning.current("assets.near_distance"). Any pair involving a variant allows tuning.current("assets.variant_distance")."""
    if not candidate.get("detailed"):
        return None
    best: tuple[str, int] | None = None
    for h, entry in denied.items():
        variant = bool(entry.get("variant", False))
        d_full = min(distance(candidate["hash"], h), distance(candidate["mirror"], h))
        limit = tuning.current("assets.variant_distance") if variant else tuning.current("assets.near_distance")
        hit = d_full if d_full <= limit else None
        for p in candidate.get("probes", []):
            d = distance(p, h)
            if d <= tuning.current("assets.variant_distance") and (hit is None or d < hit):
                hit = d
        if hit is not None and (best is None or hit < best[1]):
            best = (h, hit)
    return best
