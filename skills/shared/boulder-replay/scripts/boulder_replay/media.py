"""Read local media and export small, checked SDR previews without replacing files."""
from fractions import Fraction
import json
import math
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory


def probe(path):
    """Return (video stream, video seconds, average fps, optional audio stream)."""
    info = json.loads(sp.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", str(Path(path).resolve())]))
    streams = info["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError("No video track")
    seconds = float(video.get("duration") or info["format"]["duration"])
    rate = float(Fraction(video["avg_frame_rate"]))
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    return video, seconds, rate, audio


def verify(path, frames, fps):
    """Require the expected video grid and aligned audio, then decode both tracks."""
    video, seconds, rate, audio = probe(path)
    if (rate != fps or abs(seconds-frames/fps) > .02 or not audio
            or abs(float(audio["duration"])-seconds) > .06
            or abs(float(audio.get("start_time", 0))-float(video.get("start_time", 0))) > .02):
        raise RuntimeError("Unexpected output timing")
    report = sp.check_output([
        "ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(Path(path).resolve()),
        "-map", f"0:{video['index']}", "-map", f"0:{audio['index']}",
        "-fps_mode", "passthrough", "-progress", "pipe:1", "-f", "null", "-"], text=True)
    counts = [int(line[6:]) for line in report.splitlines() if line.startswith("frame=")]
    if not counts or counts[-1] != frames:
        raise RuntimeError("Unexpected decoded frame count")
    return video, seconds, rate, audio


def _encoder(name):
    if name == "hevc_videotoolbox":
        return ["-c:v", name, "-allow_sw", "0", "-tag:v", "hvc1"]
    if name == "h264_videotoolbox":
        return ["-c:v", name, "-allow_sw", "0"]
    if name == "libx264":
        return ["-c:v", name, "-preset", "veryfast"]
    raise ValueError("Choose a VideoToolbox encoder or explicitly select libx264")


def _sdr(video):
    return (all(video.get(k) == "bt709" for k in ("color_primaries", "color_space", "color_transfer"))
            and not any(s.get("rotation") or "DOVI" in s.get("side_data_type", "")
                        for s in video.get("side_data_list", []))
            and video.get("sample_aspect_ratio") in (None, "1:1", "N/A"))


def preview(source, output, *, mix=None, width=360, fps=24, video_kbps=350,
            audio_kbps=144, encoder="hevc_videotoolbox", card=None):
    """Encode an upright, square-pixel Rec.709 edit. No HDR conversion or silent fallback.

    The optional audio file is an already synchronized mix, not another stem.
    An ending that holds still is refused. `card` is the second where a title card or an empty
    wall takes over. The picture before it is then checked instead.
    Publish by linking a validated file on the same filesystem, never overwriting.
    """
    output = Path(output)
    if output.suffix.lower() != ".mp4" or width % 2 or any(
            type(v) is not int or v <= 0 for v in (width, fps, video_kbps, audio_kbps)):
        raise ValueError("Use .mp4, even width and positive integer rates")
    if output.exists():
        raise FileExistsError(output)
    video, seconds, _, audio = probe(source)
    if not _sdr(video):
        raise ValueError("Supply a correctly tagged, upright, square-pixel Rec.709 SDR edit")
    duration = (int(video["duration_ts"])*Fraction(video["time_base"])
                if "duration_ts" in video else Fraction(str(seconds)))
    frames = math.floor(duration*fps + Fraction(1, 2))
    if not frames or (mix is None and not audio):
        raise ValueError("Supply an edit of at least one frame and a synchronized audio mix")
    import check_ending  # Needs NumPy and OpenCV. Reading and verifying media does not.
    if issue := check_ending.problem(source, card):
        raise ValueError(issue)
    inputs = ["-i", str(Path(source).resolve())]
    if mix is not None:
        inputs += ["-i", str(Path(mix).resolve())]
    with TemporaryDirectory(dir=output.parent) as tmp:
        target = Path(tmp)/"preview.mp4"
        sp.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-n", "-filter_threads", "2",
                *inputs, "-map", f"0:{video['index']}", "-map", "1:a:0" if mix is not None else "0:a:0",
                "-map_metadata", "-1", "-map_chapters", "-1",
                "-vf", f"fps={fps},scale={width}:-2,setsar=1",
                *_encoder(encoder), "-pix_fmt", "yuv420p", "-b:v", f"{video_kbps}k",
                "-color_primaries", "bt709", "-colorspace", "bt709", "-color_trc", "bt709",
                "-c:a", "aac", "-ac", "2", "-b:a", f"{audio_kbps}k",
                "-movflags", "+faststart", str(target)], check=True)
        result, _, _, _ = verify(target, frames, fps)
        if (not _sdr(result) or result["width"] != width
                or abs(result["height"] - video["height"]*width/video["width"]) > 1
                or (encoder == "hevc_videotoolbox" and result["codec_tag_string"] != "hvc1")):
            raise RuntimeError("Unexpected preview geometry, color or tag")
        output.hardlink_to(target)
    return output
