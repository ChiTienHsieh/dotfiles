"""Render portrait replays from one reviewed timeline and one mix."""
import argparse
import json
import math
import subprocess as sp
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont, ImageFilter

import check_terms
import dolby
import seven

W, H, FPS = 1080, 1920, 60
BAND = 300


class Palette(NamedTuple):
    white: str
    lime: str
    gold: str
    ink: str
    empty: str
    speech: str


SDR = Palette("white", "#d5ff48", "#ffce52", "#0a0d1d", "#181b31", "#04060fd2")
# White at 241/255 (~94% of the encoded signal) keeps small labels bright.
HDR = Palette("#f1f1f1", "#e2ef6b", "#ebdd74", "#161726", "#222338", "#0f101ad2")

CORNERS = ("tr", "tl", "br", "bl")


def probe(path):
    info = json.loads(sp.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(path.resolve())]))
    video = next(s for s in info["streams"] if s["codec_type"] == "video"
                 and not s.get("disposition", {}).get("attached_pic"))
    seconds = float(video.get("duration", info["format"]["duration"]))
    rate = float(Fraction(video["avg_frame_rate"]))
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    print(f"{path.name}  {path.stat().st_size / 1e6:.2f} MB  {video['codec_name']} "
          f"{video['width']}x{video['height']}  {rate:.3f} fps  {seconds:.3f}s  "
          f"{'Dolby Vision 8.4' if dolby.profile84(video) else video.get('color_transfer', 'unknown')}  "
          f"audio={bool(audio)}", flush=True)
    return video, seconds, rate, audio


def check(plan, seconds, bilingual=False):
    if not plan["moves"]:
        raise ValueError("Supply at least one observed move")
    for key in ("moves", "speech", "mute"):
        last = 0
        for item in plan.get(key, []):
            start, end = item[:2]
            if not last <= start < end <= seconds + .001:
                raise ValueError(f"Invalid or overlapping {key} at {start}")
            last = end
            if key == "mute":
                if len(item) != 2:
                    raise ValueError("Mute intervals need a start and end")
            else:
                if len(item) not in (4, 5, 6, 7) or item[2] not in CORNERS:
                    raise ValueError(f"Invalid cue at {start}")
                # TW-only rows may omit English or leave its slot empty before a detail.
                if bilingual and len(item) not in (5, 7):
                    raise ValueError("Provide both translations for --bilingual")
                values = item[3:] if bilingual else item[3::2]
                if any(not isinstance(v, str) or not v.strip() for v in values):
                    raise ValueError(f"Missing caption at {start}")
    seven.check(plan.get("seven", []), seconds, bilingual)
    if "finish" in plan and not plan["moves"][-1][1] <= plan["finish"] < seconds:
        raise ValueError("Finish must follow the final move")


@lru_cache(None)
def font(family, size):
    path = sp.check_output(["fc-match", "-f", "%{file}", family], text=True)
    return ImageFont.truetype(path, size)


def fitted(text, size, width, family):
    for px in range(size, 23, -2):
        face = font(family, px)
        if face.getlength(text) <= width:
            return face
    raise ValueError(f"Shorten caption: {text}")


def center(draw, xy, text, face, color):
    x, y = xy
    a, b, c, d = draw.textbbox((0, 0), text, font=face)
    draw.text((x-(a+c)/2, y-(b+d)/2), text, font=face, fill=color)


def card(text, detail, count, total, final, family, palette):
    accent = palette.gold if final or count == total else palette.lime
    face = fitted(text, 78 if final else 67, 555, family)
    width = max(300, round(face.getlength(text))+82)
    extra = fitted(detail, 34, width-46, family) if detail else None
    im = Image.new("RGBA", (width+100, 276 if extra else 220))
    draw = ImageDraw.Draw(im)

    def bar(x, y, w, h, fill):
        s = h*.21
        draw.polygon([(x+s,y), (x+w,y), (x+w-s,y+h), (x,y+h)], fill=fill)

    bar(18, 67, width+24, 100, accent)
    bar(40, 67, width, 100, palette.ink)
    bar(width+44, 67, 31, 100, accent)
    center(draw, (width/2+40, 117), text, face, accent if count == total else palette.white)
    if count:
        label = f"Combo × {count}"
        f = font("Montserrat:style=Bold Italic", 33)
        w = round(f.getlength(label))+54
        bar(width+75-w, 16, w, 48, accent)
        center(draw, (width+75-w/2, 40), label, f, palette.ink)
    cells = min(total, 24) if count else 1
    step = (width+7)/cells
    for j in range(cells):
        lit = not count or j < math.ceil(cells*count/total)
        bar(18+j*step, 173, step-3, 8, accent if lit else palette.empty)
    if extra:
        w = round(extra.getlength(detail))+48
        bar(width+20-w, 187, w, 52, palette.ink)
        center(draw, (width+20-w/2, 213), detail, extra, palette.white)
    shade = Image.new("RGBA", im.size, palette.ink)
    shade.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(6)).point(lambda x: x*.52))
    shade.alpha_composite(im, (0, -3))
    return shade.rotate(2.75, Image.Resampling.BICUBIC, expand=True)


def speech_card(text, detail, family, palette):
    face = fitted(text, 48, 858, family)
    width = face.getlength(text)
    if detail:
        small = fitted(detail, 36, 858, family)
        width = max(width, small.getlength(detail))
    w, h = round(width)+50, 148 if detail else 92
    tile = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(tile)
    draw.rounded_rectangle((0, 0, w-1, h-1), 13, fill=palette.speech)
    center(draw, (w/2, 46), text, face, palette.white)
    if detail:
        center(draw, (w/2, 111), detail, small, palette.lime)
    return tile


def overlays(plan, language, frames, palette=SDR):
    zh = language == "TW"
    col = 3 if zh else 4
    family = "Noto Sans CJK TC:style=Bold" if zh else "Barlow Condensed:style=Bold Italic"
    dialogue = family if zh else "Montserrat:style=Bold"
    total = len(plan["moves"])
    blank = bytes(W*BAND*2*4)
    cues = []
    for row in plan.get("speech", []):
        tile = speech_card(row[col], row[col+2] if len(row) > col+2 else "", dialogue, palette)
        cues.append((*row[:2], row[2][0]+"c", tile))
    for line in plan.get("seven", []):
        for start, end, tile in seven.tiles(line, language, width=W, hdr=palette == HDR):
            cues.append((start, end, line["position"][0]+"c", tile))
    intro = min(2.35, plan["moves"][0][0], *(a for a, _, pos, _ in cues if pos == "tc"))
    if intro > .4:
        player = ("玩家 " if zh else "PLAYER ") + plan.get("player", "7.")
        cues.append((0, intro, "tr", card(player, "", 0, total, False, family, palette)))
    for i, row in enumerate(plan["moves"], 1):
        tile = card(row[col], row[col+2] if len(row) > col+2 else "", i, total, False, family, palette)
        cues.append((*row[:3], tile))
    if "finish" in plan:
        t = plan["finish"]
        tile = card("完攀！" if zh else "SEND!", "", total, total, True, family, palette)
        corner = plan["moves"][-1][2]
        end = min(t+1.8, frames/FPS, *(a for a, _, pos, _ in cues if pos == corner[0]+"c" and a > t))
        cues.append((t, end, corner, tile))

    last = None
    for i in range(frames):
        now = i/FPS
        active = []
        for start, end, corner, tile in cues:
            if start <= now < end:
                y = 0 if corner[0] == "t" else BAND
                if corner[1] == "c":
                    x = (W-tile.width)//2
                    y += (BAND-tile.height)//2
                else:
                    dx = round(55*max(0, 1-(now-start)/.19)**4)
                    x = 24-dx if corner[1] == "l" else W-tile.width-64+dx
                active.append((tile, x, y))
        if len({y // BAND for _, _, y in active}) != len(active):
            raise ValueError(f"Overlapping labels at {now:.2f}s. Move speech to the other edge.")
        if active != last:
            data = blank
            if active:
                image = Image.new("RGBA", (W, 2*BAND))
                for tile, x, y in active:
                    image.alpha_composite(tile, (x, y))
                data = image.tobytes()
            last = active
        yield data


def render(source, mix, target, plan, lang, frames, source_video, preserve):
    stream = source_video["index"]
    tone = ""
    graphics = ""
    overlay = "shortest=1"
    if preserve:
        graphics = "format=gbrap16le,zscale=matrix=bt2020nc:range=tv,format=yuva420p10le,"
        overlay += ":format=yuv420p10"
        encoder = dolby.ENCODER
    else:
        hdr = source_video.get("color_transfer")
        if hdr in ("smpte2084", dolby.HLG):
            npl = 350 if hdr == dolby.HLG else 100
            tone = (f"zscale=t=linear:npl={npl},format=gbrpf32le,zscale=p=bt709,"
                    "tonemap=hable:peak=10,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,"
                    "sidedata=mode=delete,")
        encoder = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                   "-maxrate", "18M", "-bufsize", "36M", "-pix_fmt", "yuv420p",
                   "-color_primaries", "bt709", "-colorspace", "bt709", "-color_trc", "bt709"]
    filters = (f"[0:{stream}]setpts=PTS-STARTPTS,{tone}fps={FPS}:round=down:eof_action=pass,"
               f"scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
               f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1[base];"
               f"[1:v]{graphics}split[a][b];[a]crop=iw:ih/2:0:0[top];[b]crop=iw:ih/2:0:ih/2[bot];"
               f"[base][top]overlay=0:202:{overlay}[tmp];[tmp][bot]overlay=0:1348:{overlay}[v]")
    cmd = ["ffmpeg", "-v", "error", "-n", "-i", str(source.resolve()),
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{BAND*2}", "-r", str(FPS),
           "-i", "pipe:0", "-i", str(mix.resolve()), "-filter_complex", filters,
           "-map", "[v]", "-map", "2:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
           *encoder, "-c:a", "copy",
           "-movflags", "+faststart", str(target.resolve())]
    with sp.Popen(cmd, stdin=sp.PIPE) as p:
        for data in overlays(plan, lang, frames, HDR if preserve else SDR):
            p.stdin.write(data)
        p.stdin.close()
        if p.wait():
            raise RuntimeError("Video encode failed")
    video, duration, rate, audio = probe(target)
    if (rate != FPS or abs(duration-frames/FPS) > .02 or not audio
            or abs(float(audio["duration"])-duration) > .06):
        raise RuntimeError("Unexpected output timing")
    if preserve:
        dolby.check_output(source_video, video)
        dolby.check_frames(target, video["index"], frames)
    sp.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(target.resolve()),
            "-f", "null", "-"], check=True)


if __name__ == "__main__":
    from mix import mix_audio
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--score", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--bilingual", action="store_true", help="Also export an English replay")
    parser.add_argument("--allow-duplicates", action="store_true")
    parser.add_argument("--sdr", action="store_true", help="Convert Dolby Vision 8.4 to SDR")
    args = parser.parse_args()
    video, seconds, rate, audio = probe(args.source)
    if not args.plan:
        if args.score or args.out:
            parser.error("Rendering requires --plan")
        raise SystemExit()
    if rate < 59 and not args.allow_duplicates:
        parser.error("Below 59 fps. Look for the original before duplicating frames.")
    if not args.out or not args.score:
        parser.error("Rendering requires --out and a new --score")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    check(plan, seconds, args.bilingual)
    check_terms.report(plan)
    languages = ("TW", "EN") if args.bilingual else ("TW",)
    is_dv = dolby.profile84(video)
    if dolby.side_data(video, "DOVI configuration record") and not is_dv:
        parser.error("Unsupported Dolby Vision source. Only Profile 8.4 HLG is supported.")
    preserve = is_dv and not args.sdr
    if preserve:
        help_text = sp.check_output(["ffmpeg", "-hide_banner", "-h", "encoder=libx265"],
                                    text=True)
        if "-dolbyvision" not in help_text or "yuv420p10le" not in help_text:
            parser.error("Need FFmpeg with 10-bit libx265 and -dolbyvision support")
    for lang in languages:
        if args.out.with_name(f"{args.out.name}-{lang}.mp4").exists():
            parser.error("Output exists. Choose another --out prefix.")
    # Publish only after all requested versions have passed the media checks.
    with TemporaryDirectory(dir=args.out.parent) as tmp:
        mix = Path(tmp)/"mix.m4a"
        offset = (float(audio.get("start_time", 0)) -
                  float(video.get("start_time", 0))) if audio else None
        mix_audio(args.source, args.score, mix, plan, seconds, offset)
        for lang in languages:
            render(args.source, mix, Path(tmp)/f"{lang}.mp4", plan, lang,
                   round(seconds*FPS), video, preserve)
        for lang in languages:
            target = args.out.with_name(f"{args.out.name}-{lang}.mp4")
            target.hardlink_to(Path(tmp)/f"{lang}.mp4")
