"""Draws Datum's icon: a plate with a hole, on three axes. Run it to remake the files."""

from pathlib import Path

from PIL import Image, ImageDraw

S = 1024
image = Image.new("RGBA", (S, S), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((0, 0, S - 1, S - 1), 200, fill="#232a33")

left, back, right, front = (130, 450), (512, 240), (894, 450), (512, 660)
drop = 150
draw.polygon([left, back, right, front], fill="#ff9f43")
draw.polygon([left, front, (front[0], front[1] + drop), (left[0], left[1] + drop)], fill="#8298ad")
draw.polygon([right, front, (front[0], front[1] + drop), (right[0], right[1] + drop)], fill="#5f7488")
draw.ellipse((382, 378, 642, 522), fill="#232a33")

here = Path(__file__).parent
image.resize((256, 256), Image.LANCZOS).save(here.parent / "datum" / "icon.png")
image.save(here / "datum.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
