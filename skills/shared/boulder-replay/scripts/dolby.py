"""Preserve iPhone Dolby Vision Profile 8.4 through FFmpeg's native RPU path."""
import subprocess as sp

HLG = "arib-std-b67"


def encoder(card=None):
    """Options for a 60 fps export. `card` is the second where credits or a title card start.

    Photos on an iPhone flashed the opening picture at a key frame inside the credits, and no
    check on a Mac could see it. Closed GOPs and no key frame after the credits start fixed it.
    They were only tried together, so look at it on an iPhone before dropping either.
    """
    keyint, forced = 120, []
    if card is not None:
        start = round(card*60)
        # -1 leaves every key frame after the first to -force_key_frames, even at a hard cut.
        keyint, forced = -1, ["-forced-idr", "1", "-force_key_frames",
                              f"expr:not(mod(n,120))*lt(n,{start})+eq(n,{start})"]
    return [
        "-c:v", "libx265", "-preset", "veryfast", "-crf", "18",
        "-maxrate", "19M", "-bufsize", "20M", "-pix_fmt", "yuv420p10le",
        "-color_primaries", "bt2020", "-colorspace", "bt2020nc",
        "-color_trc", HLG, "-color_range", "tv", "-tag:v", "hvc1",
        "-x265-params", f"log-level=error:pools=none:frame-threads=4:info=0:open-gop=0:keyint={keyint}",
        *forced, "-dolbyvision", "1", "-strict", "unofficial",
    ]


ENCODER = encoder()  # Scripts of finished films import this name.


def side_data(stream, kind):
    return next((s for s in stream.get("side_data_list", [])
                 if s["side_data_type"] == kind), None)


def profile84(video):
    config = side_data(video, "DOVI configuration record")
    return bool(config and config.get("dv_profile") == 8
                and config.get("dv_bl_signal_compatibility_id") == 4
                and config.get("rpu_present_flag") == 1
                and video.get("color_transfer") == HLG
                and video.get("color_primaries") == "bt2020"
                and video.get("color_space") == "bt2020nc"
                and video.get("pix_fmt") == "yuv420p10le")


def check_output(source, output):
    if not profile84(output) or output.get("codec_tag_string") != "hvc1":
        raise ValueError("Missing Dolby Vision 8.4 or 10-bit HLG output")
    ambient = side_data(source, "Ambient viewing environment")
    if ambient and ambient != side_data(output, "Ambient viewing environment"):
        raise ValueError("Ambient viewing environment changed")


def check_frames(path, stream, frames):
    # Check decoded metadata, not just the container flags.
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", str(stream), "-show_frames",
        "-show_entries", "frame=pts:frame_side_data=side_data_type",
        "-of", "csv=p=0", str(path.resolve())]
    count = 0
    missing = None
    with sp.Popen(cmd, stdout=sp.PIPE, text=True) as probe:
        for line in probe.stdout:
            if "Dolby Vision Metadata" not in line and missing is None:
                missing = count
            count += 1
        if probe.wait():
            raise RuntimeError("Failed to inspect Dolby Vision frames")
    if count != frames:
        raise ValueError("Unexpected Dolby Vision frame count")
    if missing is not None:
        raise ValueError(f"Missing Dolby Vision metadata on frame {missing}")
