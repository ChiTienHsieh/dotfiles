"""Timed caption prefixes shared by the climber's pink bubbles and off-camera quotes."""
from functools import lru_cache
import math
import subprocess as sp


def stages(line, language="TW", *, after=0, until=math.inf):
    """Return (start, stop, full text, visible prefix) states in edit seconds.

    Each chunk is [onset, new text, optional translation]. Keep inter-word
    spaces in the text. All positions can be measured against the complete line.
    """
    if language not in ("TW", "EN"):
        raise ValueError("Expected TW or EN")
    if not isinstance(line, dict) or not isinstance(line.get("chunks"), list) or not line["chunks"]:
        raise ValueError("Supply timed chunks")
    chunks, end = line["chunks"], line.get("end")
    if type(end) not in (float, int) or not math.isfinite(end) or not 0 <= after < end <= until + .001:
        raise ValueError("Invalid caption end")
    last = -1
    for chunk in chunks:
        if not isinstance(chunk, list) or len(chunk) not in ((3,) if language == "EN" else (2, 3)):
            raise ValueError("Provide a time, text and any required translation")
        at = chunk[0]
        if type(at) not in (float, int) or not (after <= at < end and at > last):
            raise ValueError("Invalid or overlapping caption time")
        if any(not isinstance(s, str) or not s.strip() for s in chunk[1:]):
            raise ValueError("Missing caption text")
        last = at
    col = 1 if language == "TW" else 2
    full = "".join(chunk[col] for chunk in chunks)
    visible = ""
    result = []
    for chunk, following in zip(chunks, chunks[1:] + [[end]]):
        visible += chunk[col]
        result.append((chunk[0], following[0], full, visible))
    return result


@lru_cache
def font(size):
    from PIL import ImageFont

    filename, index = sp.check_output(
        ["fc-match", "-f", "%{file}\\n%{index}", "Noto Sans CJK TC:style=Bold"],
        text=True).splitlines()
    return ImageFont.truetype(filename, size, index=int(index))


def friend_tiles(line, language="TW", *, width, hdr=False):
    """Yield (start, stop, RGBA image) for a one- or two-line white quote."""
    from PIL import Image, ImageDraw

    states = stages(line, language)
    rows = states[0][2].split("\n")
    if len(rows) > 2 or any(not row.strip() for row in rows) or width < 1:
        raise ValueError("Use one or two nonempty rows and a positive frame width")
    # Work at 3x on a 432-wide grid, then resize once per cue, not per frame.
    for size in range(24, 16, -1):
        face = font(size*3)
        boxes = [face.getbbox(row) for row in rows]
        body = max(r-l for l, _, r, _ in boxes) + 126
        if body <= 924:
            break
    else:
        raise ValueError("Split long speech into two cues")
    bottom = len(rows)*108 + 60
    base = Image.new("RGBA", (body+24, bottom+48))
    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle((6, 6, body+18, bottom+6), 32, "#fffdfa", "#182d3b", 4)
    draw.rounded_rectangle((33, 31, 42, bottom-18), 4, "#00857e")
    draw.polygon([(39, bottom-6), (29, bottom+33), (88, bottom-6)], "#fffdfa")
    draw.line([(39, bottom+4), (29, bottom+33), (73, bottom+4)], "#182d3b", 4)
    scale = width/(432*3)
    size = tuple(max(1, round(d*scale)) for d in base.size)
    for start, stop, _, visible in states:
        layer = base.copy()
        draw = ImageDraw.Draw(layer)
        for i, text in enumerate(visible.split("\n")):
            left, top, _, low = boxes[i]
            draw.text((66-left, 84+i*108-(top+low)//2), text, font=face, fill="#122b39")
        tile = layer.resize(size, Image.Resampling.LANCZOS)
        if hdr:
            tile = tile.point([round(v*241/255) for v in range(256)]*3 + list(range(256)))
        yield start, stop, tile
