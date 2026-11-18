import io
import random
import unittest

from PIL import Image, ImageEnhance

import ui_fixtures as fx
from ui_fixtures import assets
import image_hash


def art(seed=1, size=128) -> Image.Image:
    rng = random.Random(seed)
    img = Image.new("RGB", (size, size), (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)))
    px = img.load()
    for _ in range(14):
        x0, y0 = rng.randint(0, size - 20), rng.randint(0, size - 20)
        w, h = rng.randint(10, 60), rng.randint(10, 60)
        col = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
        for x in range(x0, min(size, x0 + w)):
            for y in range(y0, min(size, y0 + h)):
                px[x, y] = col
    return img


def encode(img: Image.Image, fmt="PNG", **kw) -> bytes:
    out = io.BytesIO()
    img.save(out, fmt, **kw)
    return out.getvalue()


class PerceptualDenylistTests(unittest.TestCase):
    def setUp(self):
        self.p = fx.Project()
        self.p.register("ui.image.bad", "image", "bad.png", data=encode(art(1)))
        assets.review_asset(self.p.root, "ui.image.bad", "reject", "protected character", reviewed_by_gm=True)

    def tearDown(self):
        self.p.cleanup()

    def _near(self, asset_id, name, data):
        rec = self.p.register(asset_id, "image", name, data=data)
        return rec["near_match"]

    def test_variants_are_flagged(self):
        base = art(1)
        variants = {
            "jpeg.jpg": encode(base, "JPEG", quality=60),
            "small.png": encode(base.resize((96, 96))),
            "bright.png": encode(ImageEnhance.Brightness(base).enhance(1.15)),
            "mirror.png": encode(base.transpose(Image.Transpose.FLIP_LEFT_RIGHT)),
            "webp.webp": encode(base, "WEBP", quality=70),
        }
        for i, (name, data) in enumerate(variants.items()):
            near = self._near(f"ui.image.v{i}", name, data)
            self.assertIsNotNone(near, name)
            self.assertEqual(near["asset_id"], "ui.image.bad")

    def test_rotations_crops_and_frames_are_flagged(self):
        base = art(1)
        w, h = base.size
        framed = Image.new("RGB", (int(w * 1.15), int(h * 1.15)), (10, 10, 10))
        framed.paste(base, ((framed.width - w) // 2, (framed.height - h) // 2))
        variants = {
            "rot90.png": encode(base.rotate(90, expand=True)),
            "rot180.jpg": encode(base.rotate(180), "JPEG", quality=80),
            "crop80.png": encode(base.crop((int(w * 0.1), int(h * 0.1), int(w * 0.9), int(h * 0.9)))),
            "corner.png": encode(base.crop((0, 0, int(w * 0.8), int(h * 0.8)))),
            "framed.png": encode(framed),
        }
        for i, (name, data) in enumerate(variants.items()):
            self.assertIsNotNone(self._near(f"ui.image.r{i}", name, data), name)

    def test_no_false_positives_across_unrelated_art(self):
        flagged = [s for s in range(2, 42) if self._near(f"ui.image.u{s}", f"u{s}.png", encode(art(s))) is not None]
        self.assertEqual(flagged, [])

    def test_unrelated_image_is_not_flagged(self):
        self.assertIsNone(self._near("ui.image.ok", "ok.png", encode(art(2))))

    def test_near_match_blocks_approval_without_override(self):
        self.p.register("ui.image.copy", "image", "copy.jpg", data=encode(art(1), "JPEG", quality=70))
        with self.assertRaises(assets.AssetError):
            assets.review_asset(self.p.root, "ui.image.copy", "approve", reviewed_by_gm=True)
        rec = assets.review_asset(self.p.root, "ui.image.copy", "approve", reviewed_by_gm=True, allow_near_match=True)
        self.assertEqual(rec["status"], "approved")
        self.assertEqual(rec["approval"]["near_match_override"]["asset_id"], "ui.image.bad")

    def test_denial_after_registration_is_caught_at_approval(self):
        self.p.register("ui.image.early", "image", "early.png", data=encode(art(3)))
        self.p.register("ui.image.later", "image", "later.png", data=encode(art(3).resize((100, 100))))
        assets.review_asset(self.p.root, "ui.image.later", "reject", "logo", reviewed_by_gm=True)
        with self.assertRaises(assets.AssetError):
            assets.review_asset(self.p.root, "ui.image.early", "approve", reviewed_by_gm=True)

    def test_revoked_images_join_the_perceptual_list(self):
        self.p.register("ui.image.good", "image", "good.png", data=encode(art(4)))
        assets.review_asset(self.p.root, "ui.image.good", "approve", reviewed_by_gm=True)
        assets.revoke_asset(self.p.root, "ui.image.good", "takedown", reviewed_by_gm=True)
        self.assertIsNotNone(self._near("ui.image.again", "again.jpg", encode(art(4), "JPEG", quality=75)))

    def test_flat_images_use_exact_matching_only(self):
        flat = encode(Image.new("RGB", (64, 64), (200, 30, 30)))
        self.p.register("ui.image.flat", "image", "flat.png", data=flat)
        assets.review_asset(self.p.root, "ui.image.flat", "reject", "test", reviewed_by_gm=True)
        other_flat = encode(Image.new("RGB", (64, 64), (20, 200, 30)))
        self.assertIsNone(self._near("ui.image.flat2", "flat2.png", other_flat))

    def test_undecodable_or_lying_images_are_rejected(self):
        broken = fx.png()[:-20]
        with self.assertRaises(assets.AssetError):
            self.p.register("ui.icon.broken", "icon", "broken.png", data=broken)
        good = encode(art(5, 32))
        lying = bytearray(good)
        lying[16:24] = (64).to_bytes(4, "big") + (64).to_bytes(4, "big")  # IHDR width and height
        with self.assertRaises(assets.AssetError):
            self.p.register("ui.icon.lying", "icon", "lying.png", data=bytes(lying))

    def test_hash_distance_helpers(self):
        h = image_hash.dhash(art(6))
        self.assertEqual(image_hash.distance(h["hash"], h["hash"]), 0)
        self.assertEqual(len(h["hash"]), 16)
        self.assertTrue(h["detailed"])


if __name__ == "__main__":
    unittest.main()
