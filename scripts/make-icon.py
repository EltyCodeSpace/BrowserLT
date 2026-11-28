# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Draw the LT Browser icon and write every size the build needs.

Usage: make-icon.py <output dir>

Writes into <output dir>:
  app_1024.png        macOS app icon on Apple's grid (824 px tile on 1024)
  logo_<n>.png        the tile edge to edge, for in-app logos (16 to 256)
  app.icns            built with iconutil from the app icon
  Assets.car          asset catalog with the AppIcon set (Info.plist
                      CFBundleIconName), compiled with Xcode's actool
The letters are drawn as shapes, so no font licence is involved.
Needs Pillow (python3 -m pip install pillow).
"""

import json
import pathlib
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops, ImageDraw, ImageFilter

S = 4096  # draw large, scale down for clean edges
TOP = (91, 155, 255)       # light end of the blue
BOTTOM = (31, 87, 195)     # dark end; the middle is the accent #2A6FDB
LOGO_SIZES = (16, 22, 24, 32, 48, 64, 128, 256)


def _tile(size):
    """The rounded blue tile with a soft glass highlight, edge to edge."""
    radius = int(size * 0.225)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius, fill=255)

    grad = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / (size - 1)
        grad.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)))
    tile = grad.resize((size, size)).convert("RGBA")

    # Glass: a soft light band over the top half.
    glow = Image.new("L", (size, size), 0)
    ImageDraw.Draw(glow).ellipse((-size * 0.4, -size * 0.8, size * 1.4, size * 0.5), fill=60)
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.12))
    white = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    tile = Image.composite(white, tile, glow)

    # A thin light rim.
    rim = Image.new("L", (size, size), 0)
    w = max(2, size // 160)
    ImageDraw.Draw(rim).rounded_rectangle((0, 0, size - 1, size - 1), radius, outline=90, width=w)
    tile = Image.composite(white, tile, rim)

    # Letters L and T, white, with a faint shadow below.
    letters = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(letters)
    stroke = size * 0.105
    r = stroke * 0.22
    top, bottom = size * 0.28, size * 0.72
    lx = size * 0.20                       # L
    d.rounded_rectangle((lx, top, lx + stroke, bottom), r, fill=255)
    d.rounded_rectangle((lx, bottom - stroke, lx + size * 0.27, bottom), r, fill=255)
    tx = size * 0.505                      # T
    d.rounded_rectangle((tx, top, tx + size * 0.31, top + stroke), r, fill=255)
    stem = tx + size * 0.155 - stroke / 2
    d.rounded_rectangle((stem, top, stem + stroke, bottom), r, fill=255)

    shadow = letters.filter(ImageFilter.GaussianBlur(size * 0.012))
    shadow = ImageChops.offset(shadow, 0, int(size * 0.012)).point(lambda v: v * 0.35)
    tile = Image.composite(Image.new("RGBA", (size, size), (10, 30, 80, 255)), tile, shadow)
    tile = Image.composite(white, tile, letters)

    tile.putalpha(ImageChops.multiply(tile.getchannel("A"), mask))
    return tile


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        return 1
    out = pathlib.Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)

    big = _tile(S)
    for n in LOGO_SIZES:
        big.resize((n, n), Image.LANCZOS).save(out / f"logo_{n}.png")

    # Apple's macOS grid: 824 px tile centred on a 1024 px canvas.
    app = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    app.alpha_composite(big.resize((824, 824), Image.LANCZOS), (100, 100))
    app.save(out / "app_1024.png")

    with tempfile.TemporaryDirectory() as tmp:
        iconset = pathlib.Path(tmp, "app.iconset")
        iconset.mkdir()
        for n in (16, 32, 128, 256, 512):
            app.resize((n, n), Image.LANCZOS).save(iconset / f"icon_{n}x{n}.png")
            app.resize((n * 2, n * 2), Image.LANCZOS).save(iconset / f"icon_{n}x{n}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out / "app.icns")], check=True)

        appiconset = pathlib.Path(tmp, "Assets.xcassets", "AppIcon.appiconset")
        appiconset.mkdir(parents=True)
        pathlib.Path(tmp, "Assets.xcassets", "Contents.json").write_text(
            json.dumps({"info": {"author": "xcode", "version": 1}}))
        images = []
        for n in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{n}x{n}{'@2x' if scale == 2 else ''}.png"
                app.resize((n * scale, n * scale), Image.LANCZOS).save(appiconset / name)
                images.append({"idiom": "mac", "size": f"{n}x{n}", "scale": f"{scale}x", "filename": name})
        (appiconset / "Contents.json").write_text(
            json.dumps({"images": images, "info": {"author": "xcode", "version": 1}}))
        subprocess.run(
            ["xcrun", "actool", "--compile", str(out), "--platform", "macosx",
             "--minimum-deployment-target", "12.0", "--app-icon", "AppIcon",
             "--output-partial-info-plist", str(pathlib.Path(tmp, "partial.plist")),
             str(pathlib.Path(tmp, "Assets.xcassets"))],
            check=True, stdout=subprocess.DEVNULL)
        # actool also writes AppIcon.icns next to Assets.car; app.icns is ours.
        pathlib.Path(out, "AppIcon.icns").unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
