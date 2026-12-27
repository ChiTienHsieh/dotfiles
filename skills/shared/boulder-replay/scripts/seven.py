"""Shared 7. character captions. Make one tile per phrase, not per frame."""
import subprocess as sp
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


def check(lines, seconds, bilingual=False):
    previous_end = 0
    lengths = (3,) if bilingual else (2, 3)
    for line in lines:
        if not isinstance(line, dict):
            raise ValueError("Each seven caption must be an object")
        parts = line.get("chunks")
        if not isinstance(line.get("pose"), str) or line["pose"] not in POSES:
            raise ValueError("Unknown seven pose")
        if line.get("position") not in ("top", "bottom") or not isinstance(parts, list) or not parts:
            raise ValueError("Set a seven caption position and supply timed chunks")
        end = line.get("end")
        if type(end) not in (float, int) or not previous_end < end <= seconds + .001:
            raise ValueError("Invalid seven caption end")
        last = -1
        for part in parts:
            if not isinstance(part, list) or len(part) not in lengths:
                raise ValueError("Provide a time, text and any required translation")
            at = part[0]
            if type(at) not in (float, int) or not (previous_end <= at < end and at > last):
                raise ValueError("Invalid or overlapping seven caption time")
            if any(not isinstance(s, str) or not s.strip() for s in part[1:]):
                raise ValueError("Missing seven caption text")
            last = at
        previous_end = end


def tiles(line, language, *, width, hdr=False):
    """Yield (start, end, RGBA tile). No future words are shown."""
    if language not in ("TW", "EN"):
        raise ValueError("Expected TW or EN")
    # Preview editors can use one line directly, without calling render.check.
    check([line], float("inf"), bilingual=language == "EN")
    chunks = line["chunks"]
    col = 1 if language == "TW" else 2
    full = "".join(part[col] for part in chunks)
    visible = ""
    for i, part in enumerate(chunks):
        visible += part[col]
        end = chunks[i+1][0] if i+1 < len(chunks) else line["end"]
        yield part[0], end, bubble(full, visible, width=width, hdr=hdr, pose=line["pose"])


@lru_cache
def font(size):
    family = "Noto Sans CJK TC:style=Bold"
    filename, index = sp.check_output(
        ["fc-match", "-f", "%{file}\\n%{index}", family], text=True).splitlines()
    return ImageFont.truetype(filename, size, index=int(index))


# At 432 px wide: height and offsets from the middle of the bubble's right edge.
POSES = {"peek": (68, -57, -82), "wave": (74, -30, -77), "climb": (82, -14, -48)}


@lru_cache
def character(pose):
    height = POSES[pose][0] * 3
    path = Path(__file__).resolve().parents[1] / "assets" / (pose + ".png")
    with Image.open(path) as im:
        width = round(im.width * height / im.height)
        return im.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)


def bubble(text, visible=None, *, pose, width=432, hdr=False):
    """Draw one RGBA tile for a frame of the given width. Hold layout while words appear."""
    if visible is None:
        visible = text
    if pose not in POSES:
        raise ValueError("Unknown seven pose")
    if not visible or not text.startswith(visible) or width < 1:
        raise ValueError("Supply a visible prefix and positive video width")
    avatar = character(pose)
    _, dx, dy = POSES[pose]
    extra = dx + round(avatar.width/3)
    # Measure the entire line once per state, including unrevealed words.
    for pt in range(24, 16, -1):
        face = font(3*pt)
        body = round(face.getlength(text)/3) + 36 - (6 if text.endswith(("？", "！")) else 0)
        if body + extra <= 306:
            break
    else:
        raise ValueError("Split long speech into two cues")
    side = 10
    cy = 81 if pose != "climb" else 55
    h = 120 if pose != "climb" else 100
    w = body + 2*side + extra
    layer = Image.new("RGBA", (3*w, 3*h))
    draw = ImageDraw.Draw(layer)
    right = side + body
    draw.rounded_rectangle((side*3, (cy-24)*3, right*3, (cy+24)*3), 51, fill="#ffdae6")
    if pose != "climb":
        mid = (side + body//2)*3
        draw.polygon([(mid-24, (cy+19)*3), (mid-66, (cy+34)*3),
                      (mid+36, (cy+19)*3)], fill="#ffdae6")
    x0, y0, _, y1 = face.getbbox(text)
    draw.text(((side+18)*3-x0, cy*3-(y0+y1)//2), visible, font=face, fill="#35182b")
    layer.alpha_composite(avatar, ((right+dx)*3, (cy+dy)*3))
    shade = Image.new("RGBA", layer.size)
    mask = layer.getchannel("A").filter(ImageFilter.GaussianBlur(7)).point(lambda x: x*.5)
    shade.paste("#291021", (0, 7), mask)
    shade.alpha_composite(layer)
    out = shade.resize((max(1, round(w*width/432)), max(1, round(h*width/432))), Image.Resampling.LANCZOS)
    if hdr:
        out = out.point([round(v*241/255) for v in range(256)]*3 + list(range(256)))
    return out
