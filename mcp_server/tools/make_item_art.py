"""Draws the bundled item art and runs it through the asset governance pipeline.

Run from the project root: python mcp_server/tools/make_item_art.py
Every picture is an original silhouette drawn here with Pillow: no third-party art. Each one is
registered as an `item_art` asset and approved, exactly as art an agent supplies would be, then the
items modules name it by asset id. The art's alpha channel is the item's shape in a grid inventory:
at 8 pixels per inventory cell, a 24 x 104 longsword covers 3 x 13 cells (docs/INVENTORY.md).
Existing approved assets are left alone; delete a record to redraw it.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ui_assets as assets

ROOT = HERE.parents[1] / "godot_project"
S = 4  # supersampling

STEEL, STEEL_D, GOLD, LEATHER, LEATHER_D, WOOD = (196, 204, 214), (120, 128, 140), (214, 170, 60), (140, 92, 52), (96, 62, 36), (122, 84, 50)
CLOTH, RED, BLUE, PAPER, BLACK, NEON, CHROME = (70, 96, 70), (190, 40, 40), (60, 110, 210), (226, 210, 168), (36, 36, 44), (60, 230, 200), (170, 180, 196)


def blade(d, cx, top, bottom, half, color=STEEL, edge=STEEL_D):
    d.polygon([(cx, top), (cx + half, top + half * 2), (cx + half, bottom), (cx - half, bottom), (cx - half, top + half * 2)], fill=color, outline=edge)
    d.line([(cx, top + half * 2), (cx, bottom)], fill=edge, width=S)


def sword(w, h, guard_y, grip, color=STEEL):
    def draw(d):
        cx, half = w * S / 2, w * S / 6
        blade(d, cx, 2 * S, guard_y * S, half, color)
        d.rectangle([0, guard_y * S, w * S - 1, (guard_y + 5) * S], fill=GOLD)
        d.rectangle([cx - 3 * S, (guard_y + 5) * S, cx + 3 * S, (guard_y + 5 + grip) * S], fill=LEATHER)
        r = 4 * S
        d.ellipse([cx - r, h * S - 2 * r - 1, cx + r, h * S - 1], fill=GOLD)
    return draw


def dagger(d):
    cx = 8 * S
    blade(d, cx, 2 * S, 36 * S, 4 * S)
    d.rectangle([0, 36 * S, 16 * S - 1, 40 * S], fill=GOLD)
    d.rectangle([cx - 2 * S, 40 * S, cx + 2 * S, 50 * S], fill=LEATHER)
    d.ellipse([cx - 3 * S, 50 * S, cx + 3 * S, 56 * S - 1], fill=GOLD)


def war_axe(d):
    d.rectangle([22 * S, 6 * S, 28 * S, 96 * S - 1], fill=WOOD)
    d.chord([0, 0, 30 * S, 46 * S], 90, 270, fill=STEEL, outline=STEEL_D)
    d.rectangle([14 * S, 12 * S, 26 * S, 34 * S], fill=STEEL_D)
    d.polygon([(28 * S, 16 * S), (40 * S - 1, 12 * S), (40 * S - 1, 30 * S), (28 * S, 26 * S)], fill=STEEL)


def mace(d):
    d.rectangle([13 * S, 26 * S, 19 * S, 88 * S - 1], fill=WOOD)
    d.ellipse([3 * S, 4 * S, 29 * S, 30 * S], fill=STEEL, outline=STEEL_D)
    for x0, y0, x1, y1 in ((14, 0, 18, 6), (14, 28, 18, 34), (0, 15, 5, 19), (27, 15, 32, 19)):
        d.rectangle([x0 * S, y0 * S, x1 * S - 1, y1 * S - 1], fill=STEEL_D)


def round_shield(d):
    d.ellipse([0, 0, 64 * S - 1, 64 * S - 1], fill=STEEL_D)
    d.ellipse([4 * S, 4 * S, 60 * S, 60 * S], fill=WOOD)
    d.ellipse([24 * S, 24 * S, 40 * S, 40 * S], fill=STEEL, outline=STEEL_D)


def cap(d):
    d.pieslice([0, 4 * S, 40 * S - 1, 52 * S], 180, 360, fill=LEATHER, outline=LEATHER_D)
    d.rectangle([0, 24 * S, 40 * S - 1, 32 * S - 1], fill=LEATHER_D)


def helm(d, color=STEEL, visor=BLACK):
    d.rounded_rectangle([2 * S, 0, 38 * S, 40 * S - 1], radius=14 * S, fill=color, outline=STEEL_D)
    d.rectangle([8 * S, 16 * S, 32 * S, 21 * S], fill=visor)
    d.rectangle([18 * S, 21 * S, 22 * S, 36 * S], fill=visor)


def torso(w, h, color, trim, sleeves=12):
    def draw(d):
        sw = sleeves * S
        d.polygon([(sw, 0), (w * S - sw, 0), (w * S - 1, 10 * S), (w * S - 1, (h // 2) * S), (w * S - sw, (h // 2 - 4) * S),
                   (w * S - sw, h * S - 1), (sw, h * S - 1), (sw, (h // 2 - 4) * S), (0, (h // 2) * S), (0, 10 * S)], fill=color, outline=trim)
        d.polygon([(w * S / 2 - 8 * S, 0), (w * S / 2 + 8 * S, 0), (w * S / 2, 10 * S)], fill=(0, 0, 0, 0))
        d.line([(w * S / 2, 10 * S), (w * S / 2, h * S - 1)], fill=trim, width=S)
    return draw


def plate(d):
    torso(72, 96, STEEL, STEEL_D, 14)(d)
    d.ellipse([0, 0, 26 * S, 22 * S], fill=STEEL_D)
    d.ellipse([46 * S, 0, 72 * S - 1, 22 * S], fill=STEEL_D)


def gloves(d):
    d.rounded_rectangle([2 * S, 8 * S, 22 * S, 32 * S - 1], radius=5 * S, fill=LEATHER)
    for i in range(4):
        d.rounded_rectangle([(3 + i * 5) * S, 0, (7 + i * 5) * S, 12 * S], radius=2 * S, fill=LEATHER)
    d.rounded_rectangle([20 * S, 12 * S, 31 * S, 19 * S], radius=3 * S, fill=LEATHER_D)


def boots(d):
    d.rectangle([4 * S, 0, 18 * S, 34 * S], fill=LEATHER)
    d.rounded_rectangle([4 * S, 26 * S, 32 * S - 1, 40 * S - 1], radius=4 * S, fill=LEATHER)
    d.rectangle([4 * S, 34 * S, 32 * S - 1, 40 * S - 1], fill=LEATHER_D)


def glove(color=LEATHER, trim=LEATHER_D):
    def draw(d):
        d.rounded_rectangle([2 * S, 8 * S, 22 * S, 32 * S - 1], radius=5 * S, fill=color, outline=trim)
        for i in range(4):
            d.rounded_rectangle([(3 + i * 5) * S, 0, (7 + i * 5) * S, 12 * S], radius=2 * S, fill=color, outline=trim)
        d.rounded_rectangle([20 * S, 12 * S, 31 * S, 19 * S], radius=3 * S, fill=trim)
    return draw


def boot(color=LEATHER, trim=LEATHER_D):
    def draw(d):
        d.rectangle([4 * S, 0, 18 * S, 34 * S], fill=color, outline=trim)
        d.rounded_rectangle([4 * S, 26 * S, 32 * S - 1, 40 * S - 1], radius=4 * S, fill=color, outline=trim)
        d.rectangle([4 * S, 34 * S, 32 * S - 1, 40 * S - 1], fill=trim)
    return draw


def loincloth(d):
    d.rectangle([0, 0, 32 * S - 1, 5 * S], fill=LEATHER_D)
    d.polygon([(6 * S, 5 * S), (26 * S, 5 * S), (22 * S, 32 * S - 1), (10 * S, 32 * S - 1)], fill=PAPER, outline=LEATHER_D)


def trousers(d):
    d.rectangle([0, 0, 40 * S - 1, 10 * S], fill=CLOTH, outline=BLACK)
    d.polygon([(0, 10 * S), (19 * S, 10 * S), (17 * S, 80 * S - 1), (2 * S, 80 * S - 1)], fill=CLOTH, outline=BLACK)
    d.polygon([(21 * S, 10 * S), (40 * S - 1, 10 * S), (38 * S, 80 * S - 1), (23 * S, 80 * S - 1)], fill=CLOTH, outline=BLACK)


def vambrace(d):
    d.polygon([(2 * S, 0), (22 * S, 0), (20 * S, 40 * S - 1), (4 * S, 40 * S - 1)], fill=STEEL, outline=STEEL_D)
    for y in (10, 20, 30):
        d.line([(3 * S, y * S), (21 * S, y * S)], fill=STEEL_D, width=S)


def pauldron(d):
    d.pieslice([0, 0, 40 * S - 1, 48 * S], 180, 360, fill=STEEL, outline=STEEL_D)
    d.pieslice([4 * S, 10 * S, 36 * S, 50 * S], 180, 360, fill=STEEL_D)
    d.rectangle([0, 24 * S, 40 * S - 1, 32 * S - 1], fill=STEEL)


def greave(d):
    d.rounded_rectangle([3 * S, 0, 21 * S, 48 * S - 1], radius=6 * S, fill=STEEL, outline=STEEL_D)
    d.line([(12 * S, 2 * S), (12 * S, 46 * S)], fill=STEEL_D, width=S)


def cloak(d):
    d.polygon([(16 * S, 0), (40 * S, 0), (56 * S - 1, 88 * S - 1), (0, 88 * S - 1)], fill=RED, outline=(110, 20, 20))
    d.ellipse([22 * S, 0, 34 * S, 8 * S], fill=GOLD)


def shortbow(d):
    d.arc([0, 0, 24 * S, 96 * S - 1], 270, 90, fill=WOOD, width=4 * S)
    d.line([(12 * S, 2 * S), (12 * S, 94 * S)], fill=PAPER, width=S)
    d.rectangle([18 * S, 42 * S, 24 * S - 1, 54 * S], fill=LEATHER_D)


def ring(d):
    d.ellipse([0, 0, 16 * S - 1, 16 * S - 1], fill=GOLD)
    d.ellipse([4 * S, 4 * S, 12 * S, 12 * S], fill=(0, 0, 0, 0))
    d.ellipse([5 * S, 0, 11 * S, 5 * S], fill=RED)


def amulet(d):
    d.line([(1 * S, 0), (12 * S, 26 * S)], fill=GOLD, width=2 * S)
    d.line([(23 * S, 0), (12 * S, 26 * S)], fill=GOLD, width=2 * S)
    d.ellipse([4 * S, 22 * S, 20 * S, 38 * S], fill=GOLD)
    d.ellipse([8 * S, 26 * S, 16 * S, 34 * S], fill=BLUE)


def potion(d):
    d.rectangle([6 * S, 0, 10 * S, 8 * S], fill=WOOD)
    d.ellipse([0, 6 * S, 16 * S - 1, 24 * S - 1], fill=(220, 220, 230))
    d.ellipse([2 * S, 11 * S, 14 * S, 22 * S], fill=RED)


def vial(color):
    def draw(d):
        d.rectangle([6 * S, 0, 10 * S, 8 * S], fill=WOOD)
        d.ellipse([0, 6 * S, 16 * S - 1, 24 * S - 1], fill=(220, 220, 230))
        d.ellipse([2 * S, 11 * S, 14 * S, 22 * S], fill=color)
    return draw


def herb(d):
    d.line([(8 * S, 15 * S), (8 * S, 6 * S)], fill=(70, 120, 50), width=S)
    d.ellipse([1 * S, 2 * S, 8 * S, 8 * S], fill=(90, 160, 70))
    d.ellipse([8 * S, 0, 15 * S, 7 * S], fill=(110, 180, 80))
    d.ellipse([4 * S, 7 * S, 12 * S, 12 * S], fill=(80, 150, 60))


def fang(d):
    d.polygon([(3 * S, 0), (13 * S, 0), (9 * S, 15 * S), (7 * S, 15 * S)], fill=(232, 224, 200), outline=(170, 160, 130))


def crystal(d):
    d.polygon([(8 * S, 0), (14 * S, 6 * S), (11 * S, 15 * S), (5 * S, 15 * S), (2 * S, 6 * S)], fill=(150, 190, 230), outline=(90, 120, 170))


def dust(d):
    d.ellipse([1 * S, 5 * S, 15 * S, 15 * S], fill=(120, 90, 160))
    d.rectangle([5 * S, 1 * S, 11 * S, 6 * S], fill=(140, 110, 180))
    for x, y in ((4, 9), (9, 8), (7, 12), (11, 11)):
        d.ellipse([x * S, y * S, (x + 2) * S, (y + 2) * S], fill=(230, 210, 255))


def handle_tool(head):
    """A wooden haft with a head drawn by `head` at the top."""
    def draw(d):
        d.rectangle([6 * S, 8 * S, 10 * S, d.im.size[1] - 1], fill=WOOD, outline=LEATHER_D)
        head(d)
    return draw


def axe_head(d):
    d.polygon([(2 * S, 2 * S), (14 * S, 0), (14 * S, 12 * S), (2 * S, 10 * S)], fill=STEEL, outline=STEEL_D)


def pick_head(d):
    d.polygon([(0, 6 * S), (8 * S, 0), (16 * S - 1, 6 * S), (8 * S, 4 * S)], fill=STEEL_D, outline=STEEL_D)


def spade_head(d):
    d.rounded_rectangle([1 * S, 0, 15 * S, 12 * S], radius=3 * S, fill=STEEL, outline=STEEL_D)


def hammer_head(d):
    d.rectangle([0, 0, 16 * S - 1, 8 * S], fill=STEEL_D, outline=BLACK)


def small_blade(color=STEEL):
    def draw(d):
        d.polygon([(5 * S, 0), (11 * S, 4 * S), (11 * S, 22 * S), (5 * S, 22 * S)], fill=color, outline=STEEL_D)
        d.rectangle([5 * S, 22 * S, 11 * S, 36 * S - 1], fill=LEATHER_D)
    return draw


def sickle(d):
    d.arc([0, 0, 16 * S - 1, 24 * S], 180, 360, fill=STEEL, width=3 * S)
    d.rectangle([12 * S, 12 * S, 16 * S - 1, 32 * S - 1], fill=WOOD)


def saw(d):
    d.polygon([(0, 4 * S), (40 * S - 1, 0), (40 * S - 1, 10 * S), (0, 12 * S)], fill=STEEL, outline=STEEL_D)
    for x in range(0, 40, 4):
        d.polygon([(x * S, 12 * S), ((x + 2) * S, 15 * S), ((x + 4) * S, 12 * S)], fill=STEEL_D)
    d.rectangle([36 * S, 0, 48 * S - 1, 16 * S - 1], fill=WOOD)


def mortar(d):
    d.pieslice([0, 0, 24 * S - 1, 24 * S - 1], 0, 180, fill=(150, 150, 140), outline=STEEL_D)
    d.line([(14 * S, 0), (22 * S, 10 * S)], fill=WOOD, width=3 * S)


def stylus(d):
    d.polygon([(4 * S, 0), (6 * S, 0), (6 * S, 26 * S), (5 * S, 32 * S - 1), (4 * S, 26 * S)], fill=GOLD, outline=(150, 110, 40))


def picks(d):
    for x in (2, 6, 10):
        d.rectangle([x * S, 2 * S, (x + 1) * S, 22 * S], fill=STEEL_D)
        d.rectangle([x * S, 20 * S, (x + 3) * S, 21 * S], fill=STEEL_D)
    d.rectangle([0, 0, 16 * S - 1, 3 * S], fill=LEATHER)


def box(color, lid):
    def draw(d):
        d.rectangle([0, 4 * S, 24 * S - 1, 16 * S - 1], fill=color, outline=lid)
        d.rectangle([0, 0, 24 * S - 1, 5 * S], fill=lid)
    return draw


def roll(color, tie):
    def draw(d):
        d.rounded_rectangle([0, 0, 40 * S - 1, 16 * S - 1], radius=7 * S, fill=color, outline=tie)
        for x in (10, 28):
            d.rectangle([x * S, 0, (x + 2) * S, 16 * S - 1], fill=tie)
    return draw


def coil(d):
    for r in (12, 8, 4):
        d.ellipse([(12 - r) * S, (12 - r) * S, (12 + r) * S, (12 + r) * S], outline=(180, 150, 100), width=2 * S)


def bar(color, edge, w, h):
    def draw(d):
        d.rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=2 * S, fill=color, outline=edge)
    return draw


def lump(color, edge):
    def draw(d):
        d.polygon([(2 * S, 4 * S), (8 * S, 0), (15 * S, 3 * S), (16 * S - 1, 12 * S), (8 * S, 16 * S - 1), (0, 11 * S)], fill=color, outline=edge)
    return draw


def nails(d):
    for x in (2, 7, 12):
        d.rectangle([x * S, 3 * S, (x + 1) * S, 15 * S], fill=STEEL_D)
        d.rectangle([(x - 1) * S, 2 * S, (x + 2) * S, 3 * S], fill=STEEL)


def torch(d):
    d.rectangle([6 * S, 8 * S, 10 * S, 32 * S - 1], fill=WOOD)
    d.ellipse([2 * S, 0, 14 * S, 12 * S], fill=(232, 116, 44))
    d.ellipse([5 * S, 3 * S, 11 * S, 10 * S], fill=(250, 210, 90))


def meat(color, bone=True):
    def draw(d):
        d.ellipse([0, 2 * S, 20 * S, 14 * S], fill=color, outline=(110, 40, 40))
        if bone:
            d.rectangle([16 * S, 6 * S, 24 * S - 1, 9 * S], fill=PAPER)
    return draw


def fish(color):
    def draw(d):
        d.ellipse([0, 2 * S, 18 * S, 10 * S], fill=color, outline=STEEL_D)
        d.polygon([(17 * S, 6 * S), (24 * S - 1, 0), (24 * S - 1, 12 * S - 1)], fill=color, outline=STEEL_D)
    return draw


def berries(d):
    for x, y in ((2, 6), (7, 3), (9, 9), (4, 11), (11, 5)):
        d.ellipse([x * S, y * S, (x + 5) * S, (y + 5) * S], fill=(130, 40, 90), outline=(80, 20, 60))


def flask(color):
    def draw(d):
        d.rectangle([5 * S, 0, 11 * S, 6 * S], fill=WOOD)
        d.rounded_rectangle([0, 5 * S, 16 * S - 1, 24 * S - 1], radius=4 * S, fill=(200, 200, 205), outline=STEEL_D)
        d.rounded_rectangle([2 * S, 12 * S, 14 * S, 22 * S], radius=3 * S, fill=color)
    return draw


def skin(d):
    d.rounded_rectangle([2 * S, 4 * S, 18 * S, 28 * S - 1], radius=6 * S, fill=LEATHER, outline=LEATHER_D)
    d.rectangle([7 * S, 0, 13 * S, 5 * S], fill=LEATHER_D)


def rod(d):
    d.line([(2 * S, 47 * S), (14 * S, 0)], fill=WOOD, width=2 * S)
    d.line([(14 * S, 0), (15 * S, 30 * S)], fill=PAPER, width=1)
    d.ellipse([3 * S, 38 * S, 9 * S, 44 * S], fill=STEEL_D)


def scroll(seal):
    def draw(d):
        d.rectangle([2 * S, 3 * S, 14 * S, 29 * S], fill=PAPER)
        d.rounded_rectangle([0, 0, 16 * S - 1, 5 * S], radius=2 * S, fill=WOOD)
        d.rounded_rectangle([0, 27 * S, 16 * S - 1, 32 * S - 1], radius=2 * S, fill=WOOD)
        d.ellipse([5 * S, 13 * S, 11 * S, 19 * S], fill=seal)
    return draw


def kit(color, handle):
    def draw(d):
        d.rectangle([0, 8 * S, 32 * S - 1, 24 * S - 1], fill=color)
        d.rectangle([10 * S, 2 * S, 22 * S, 8 * S], outline=handle, width=2 * S)
        d.rectangle([0, 13 * S, 32 * S - 1, 15 * S], fill=handle)
    return draw


def bag(w, h, color, trim):
    def draw(d):
        d.rounded_rectangle([0, 10 * S, w * S - 1, h * S - 1], radius=6 * S, fill=color, outline=trim)
        d.arc([w * S / 4, 0, w * S * 3 / 4, 22 * S], 180, 360, fill=trim, width=3 * S)
        d.rectangle([4 * S, 10 * S, w * S - 4 * S, 20 * S], fill=trim)
    return draw


def pistol(d):
    d.rectangle([0, 2 * S, 48 * S - 1, 12 * S], fill=BLACK)
    d.polygon([(30 * S, 12 * S), (44 * S, 12 * S), (40 * S, 32 * S - 1), (27 * S, 32 * S - 1)], fill=(60, 60, 70))
    d.rectangle([24 * S, 12 * S, 30 * S, 18 * S], outline=BLACK, width=S)


def smg(d):
    d.rectangle([0, 6 * S, 56 * S, 16 * S], fill=BLACK)
    d.rectangle([56 * S, 8 * S, 72 * S - 1, 13 * S], fill=(60, 60, 70))
    d.rectangle([22 * S, 16 * S, 28 * S, 40 * S - 1], fill=(60, 60, 70))
    d.polygon([(38 * S, 16 * S), (46 * S, 16 * S), (44 * S, 30 * S), (37 * S, 30 * S)], fill=BLACK)
    d.rectangle([4 * S, 0, 12 * S, 6 * S], fill=NEON)


def mono_blade(d):
    d.polygon([(8 * S, 0), (11 * S, 6 * S), (10 * S, 56 * S), (6 * S, 56 * S), (5 * S, 6 * S)], fill=NEON)
    d.rectangle([2 * S, 56 * S, 14 * S, 59 * S], fill=CHROME)
    d.rectangle([5 * S, 59 * S, 11 * S, 80 * S - 1], fill=BLACK)


def street_helmet(d):
    helm(d, (54, 58, 70), NEON)


def chip(color):
    def draw(d):
        d.rectangle([3 * S, 3 * S, 13 * S, 13 * S], fill=(40, 70, 50))
        d.rectangle([6 * S, 6 * S, 10 * S, 10 * S], fill=color)
        for i in range(3):
            o = (4 + i * 3) * S
            for box in ([o, 0, o + S, 3 * S], [o, 13 * S, o + S, 16 * S - 1], [0, o, 3 * S, o + S], [13 * S, o, 16 * S - 1, o + S]):
                d.rectangle(box, fill=CHROME)
    return draw


def stim(d):
    d.rectangle([5 * S, 6 * S, 11 * S, 24 * S], fill=(210, 230, 230), outline=CHROME)
    d.rectangle([6 * S, 12 * S, 10 * S, 23 * S], fill=NEON)
    d.rectangle([2 * S, 0, 14 * S, 3 * S], fill=CHROME)
    d.rectangle([7 * S, 3 * S, 9 * S, 6 * S], fill=CHROME)
    d.line([(8 * S, 24 * S), (8 * S, 32 * S - 1)], fill=CHROME, width=S)


ART = {
    "fantasy": {
        "dagger": (16, 56, dagger), "longsword": (24, 104, sword(24, 104, 76, 14)), "greatsword": (32, 136, sword(32, 136, 100, 22)),
        "war_axe": (40, 96, war_axe), "mace": (32, 88, mace), "round_shield": (64, 64, round_shield),
        "leather_cap": (40, 32, cap), "iron_helm": (40, 40, helm), "leather_armor": (64, 80, torso(64, 80, LEATHER, LEATHER_D)),
        "chain_mail": (64, 88, torso(64, 88, STEEL_D, (80, 86, 96))), "plate_armor": (72, 96, plate), "gloves": (32, 32, gloves),
        "glove": (32, 32, glove()), "boot": (32, 40, boot()), "gauntlet": (32, 32, glove(STEEL, STEEL_D)), "sabaton": (32, 40, boot(STEEL, STEEL_D)),
        "loincloth": (32, 32, loincloth), "linen_shirt": (64, 72, torso(64, 72, PAPER, (150, 130, 100), 16)),
        "trousers": (40, 80, trousers), "gambeson": (64, 80, torso(64, 80, (170, 150, 110), (120, 100, 70))),
        "vambrace": (24, 40, vambrace), "pauldron": (40, 32, pauldron), "greave": (24, 48, greave), "cloak": (56, 88, cloak), "shortbow": (24, 96, shortbow),
        "boots": (32, 40, boots), "ring": (16, 16, ring), "amulet": (24, 40, amulet), "healing_potion": (16, 24, potion),
        "identify_scroll": (16, 32, scroll(BLUE)), "mending_scroll": (16, 32, scroll(RED)), "repair_kit": (32, 24, kit(WOOD, STEEL_D)),
        "satchel": (48, 40, bag(48, 40, LEATHER, LEATHER_D)),
        "potion": (16, 24, vial(BLUE)), "herb": (16, 16, herb), "creature_part": (16, 16, fang), "mineral": (16, 16, crystal),
        "arcane_dust": (16, 16, dust),
        "hatchet": (16, 48, handle_tool(axe_head)), "pickaxe": (16, 56, handle_tool(pick_head)), "shovel": (16, 64, handle_tool(spade_head)),
        "smiths_hammer": (16, 40, handle_tool(hammer_head)), "skinning_knife": (16, 36, small_blade()), "sickle": (16, 32, sickle),
        "saw": (48, 16, saw), "mortar_and_pestle": (24, 16, mortar), "enchanters_stylus": (8, 32, stylus), "lockpicks": (16, 24, picks),
        "tinderbox": (24, 16, box(WOOD, LEATHER_D)), "bedroll": (40, 16, roll(CLOTH, LEATHER_D)), "rope": (24, 24, coil),
        "whetstone": (24, 8, bar((120, 120, 130), STEEL_D, 24, 8)), "log": (40, 16, bar(WOOD, LEATHER_D, 40, 16)),
        "branch": (32, 8, bar(LEATHER, LEATHER_D, 32, 8)), "plank": (48, 8, bar((190, 150, 100), WOOD, 48, 8)),
        "stone": (16, 16, lump((140, 140, 134), (90, 90, 86))), "iron_ore": (16, 16, lump((120, 80, 60), (70, 50, 40))),
        "nails": (16, 16, nails), "torch": (16, 32, torch),
        "raw_meat": (24, 16, meat((190, 70, 70))), "cooked_meat": (24, 16, meat((130, 70, 40))), "jerky": (24, 16, meat((100, 50, 30), False)),
        "raw_fish": (24, 12, fish((150, 170, 190))), "cooked_fish": (24, 12, fish((170, 120, 70))), "berries": (16, 16, berries),
        "dirty_water": (16, 24, flask((120, 110, 70))), "clean_water": (16, 24, flask((110, 170, 230))), "herbal_tea": (16, 24, flask((150, 120, 60))),
        "waterskin": (20, 28, skin), "fishing_rod": (16, 48, rod),
    },
    "street": {
        "pistol": (48, 32, pistol), "smg": (72, 40, smg), "mono_blade": (16, 80, mono_blade),
        "armor_jacket": (64, 72, torso(64, 72, (50, 50, 60), NEON)), "tactical_vest": (64, 80, torso(64, 80, CLOTH, BLACK, 10)),
        "helmet": (40, 40, street_helmet), "neural_chip": (16, 16, chip(NEON)), "stim_pack": (16, 32, stim),
        "scanner_chip": (16, 16, chip(BLUE)), "tool_kit": (32, 24, kit((180, 120, 30), BLACK)), "duffel_bag": (64, 40, bag(64, 40, BLACK, (90, 90, 100))),
    },
}


def render(w: int, h: int, draw) -> Image.Image:
    big = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    draw(ImageDraw.Draw(big))
    return big.resize((w, h), Image.BOX)


def asset_id(theme: str, base: str) -> str:
    return f"item.{theme}.{base}"


def main() -> None:
    incoming = ROOT / "generated_resources" / "creative_services" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    made = []
    for theme, pieces in ART.items():
        for base, (w, h, draw) in pieces.items():
            aid = asset_id(theme, base)
            if (ROOT / "content" / "ui" / "assets" / f"{aid}.json").exists():
                continue
            name = f"item_{theme}_{base}.png"
            render(w, h, draw).save(incoming / name, optimize=True)
            assets.register_asset(ROOT, aid, "item_art", name,
                                  {"type": "generated", "holder": "Godot Game Master Starter", "source": "procedural script"},
                                  {"origin": "generated", "creator": "make_item_art.py", "tool": "pillow"}, ["item", theme], role="coding")
            assets.review_asset(ROOT, aid, "approve", "Bundled item art, drawn by make_item_art.py.", reviewed_by_gm=True)
            (incoming / name).unlink()
            made.append(aid)
    print(f"registered and approved {len(made)} item art assets")


if __name__ == "__main__":
    main()
