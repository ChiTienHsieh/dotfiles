"""Pink speech bubbles for the climber, 7. Make one tile per phrase, not per frame."""
from PIL import Image, ImageDraw, ImageFilter

from boulder_replay.captions import font, stages


def _states(line, language, **bounds):
    if not isinstance(line, dict):
        raise ValueError("Each seven caption must be an object")
    if line.get("position") not in ("top", "bottom"):
        raise ValueError("Set a seven caption position")
    return stages(line, language, **bounds)


def check(lines, seconds, bilingual=False):
    previous_end = 0
    for line in lines:
        _states(line, "EN" if bilingual else "TW", after=previous_end, until=seconds)
        previous_end = line["end"]


def tiles(line, language, *, width, hdr=False):
    """Yield (start, end, RGBA tile). No future words are shown."""
    for start, end, full, visible in _states(line, language):
        yield start, end, bubble(full, visible, width=width, hdr=hdr)


def bubble(text, visible=None, *, width=432, hdr=False):
    """Draw one RGBA tile for a frame of the given width. Hold layout while words appear."""
    if visible is None:
        visible = text
    if not visible or not text.startswith(visible) or width < 1:
        raise ValueError("Supply a visible prefix and positive video width")
    # Measure the entire line once per state, including unrevealed words.
    for pt in range(24, 16, -1):
        face = font(3*pt)
        body = round(face.getlength(text)/3) + 36 - (6 if text.endswith(("？", "！")) else 0)
        if body <= 306:
            break
    else:
        raise ValueError("Split long speech into two cues")
    side, cy, h = 10, 34, 80
    w = body + 2*side
    layer = Image.new("RGBA", (3*w, 3*h))
    draw = ImageDraw.Draw(layer)
    right = side + body
    draw.rounded_rectangle((side*3, (cy-24)*3, right*3, (cy+24)*3), 51, fill="#ffdae6")
    # The tail is at the lower right. Quotes from friends have theirs at the lower left.
    draw.polygon([((right-46)*3, (cy+19)*3), ((right-12)*3, (cy+34)*3),
                  ((right-26)*3, (cy+19)*3)], fill="#ffdae6")
    x0, y0, _, y1 = face.getbbox(text)
    draw.text(((side+18)*3-x0, cy*3-(y0+y1)//2), visible, font=face, fill="#35182b")
    shade = Image.new("RGBA", layer.size)
    mask = layer.getchannel("A").filter(ImageFilter.GaussianBlur(7)).point(lambda x: x*.5)
    shade.paste("#291021", (0, 7), mask)
    shade.alpha_composite(layer)
    out = shade.resize((max(1, round(w*width/432)), max(1, round(h*width/432))), Image.Resampling.LANCZOS)
    if hdr:
        out = out.point([round(v*241/255) for v in range(256)]*3 + list(range(256)))
    return out
